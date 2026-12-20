// Execute the compiled Wasm in the VM. MultiTest supplies the transactional storage
// and bank module, including rollback of an earlier message in a failed batch.
use cosmwasm_std::{
    coin, coins, to_json_binary, Addr, Binary, CosmosMsg, Deps, DepsMut, Empty, Env, MessageInfo,
    Order, Reply, Response, StdError, StdResult, Storage, WasmMsg,
};
use cosmwasm_vm::{
    call_execute, call_instantiate, call_query,
    testing::{mock_instance_with_gas_limit, MockApi, MockQuerier, MockStorage},
    Instance, Storage as VmStorage,
};
use cw_multi_test::{App, Contract, Executor};
use serde_json::json;
use std::{cell::Cell, env, fs, rc::Rc};

type Vm = Instance<MockApi, MockStorage, MockQuerier>;
#[derive(Clone, Copy, Default)]
struct Cost {
    internal: u64,
    external: u64,
}

impl Cost {
    fn total(self) -> u64 {
        self.internal + self.external
    }

    fn add_call(&mut self, before: cosmwasm_vm::GasReport, after: cosmwasm_vm::GasReport) {
        let internal = after.used_internally - before.used_internally;
        let external = after.used_externally - before.used_externally;
        assert_eq!(before.remaining - after.remaining, internal + external);
        self.internal += internal;
        self.external += external;
    }
}

struct Module(Vec<u8>, Rc<Cell<Cost>>);

impl Module {
    fn open(&self, store: &dyn Storage) -> Vm {
        let mut vm = mock_instance_with_gas_limit(&self.0, 100_000_000_000_000);
        vm.with_storage(|guest| {
            for (k, v) in store.range(None, None, Order::Ascending) {
                guest.set(&k, &v).0.unwrap();
            }
            Ok(())
        })
        .unwrap();
        vm
    }
    fn persist(vm: &mut Vm, store: &mut dyn Storage) {
        let records = vm
            .with_storage(|guest| {
                let iter = guest.scan(None, None, Order::Ascending).0.unwrap();
                Ok(guest.all(iter).0.unwrap())
            })
            .unwrap();
        let keys: Vec<_> = store.range_keys(None, None, Order::Ascending).collect();
        for key in keys {
            store.remove(&key);
        }
        for (key, value) in records {
            store.set(&key, &value);
        }
    }
}
impl Contract<Empty> for Module {
    fn instantiate(
        &self,
        deps: DepsMut,
        env: Env,
        info: MessageInfo,
        msg: Vec<u8>,
    ) -> StdResult<Response> {
        let mut vm = self.open(deps.storage);
        let before = vm.create_gas_report();
        let result = call_instantiate(&mut vm, &env, &info, &msg).map_err(StdError::msg)?;
        let mut cost = self.1.get();
        cost.add_call(before, vm.create_gas_report());
        self.1.set(cost);
        let result = result.into_result().map_err(StdError::msg)?;
        Self::persist(&mut vm, deps.storage);
        Ok(result)
    }
    fn execute(
        &self,
        deps: DepsMut,
        env: Env,
        info: MessageInfo,
        msg: Vec<u8>,
    ) -> StdResult<Response> {
        let mut vm = self.open(deps.storage);
        let before = vm.create_gas_report();
        let result = call_execute(&mut vm, &env, &info, &msg).map_err(StdError::msg)?;
        let mut cost = self.1.get();
        cost.add_call(before, vm.create_gas_report());
        self.1.set(cost);
        let result = result.into_result().map_err(StdError::msg)?;
        Self::persist(&mut vm, deps.storage);
        Ok(result)
    }
    fn query(&self, deps: Deps, env: Env, msg: Vec<u8>) -> StdResult<Binary> {
        call_query(&mut self.open(deps.storage), &env, &msg)
            .map_err(StdError::msg)?
            .into_result()
            .map_err(StdError::msg)
    }
    fn sudo(&self, _: DepsMut, _: Env, _: Vec<u8>) -> StdResult<Response> {
        Err(StdError::msg("unsupported sudo"))
    }
    fn migrate(&self, _: DepsMut, _: Env, _: Vec<u8>) -> StdResult<Response> {
        Err(StdError::msg("unsupported migrate"))
    }
    fn reply(&self, _: DepsMut, _: Env, _: Reply) -> StdResult<Response> {
        Err(StdError::msg("unsupported reply"))
    }
}

fn main() {
    let args: Vec<_> = env::args().skip(1).collect();
    let wasm = fs::read(&args[0]).unwrap();
    let cases = fs::read_to_string(&args[1]).unwrap();
    let mut app = App::new(|router, api, storage| {
        router
            .bank
            .init_balance(
                storage,
                &api.addr_make("funder"),
                coins(1_000_000u128, "utest"),
            )
            .unwrap();
    });
    let meter = Rc::new(Cell::new(Cost::default()));
    let bytes = wasm.len();
    let id = app.store_code(Box::new(Module(wasm, meter.clone())));
    let actor = |label: &str| cosmwasm_std::testing::MockApi::default().addr_make(label);
    let first = actor("first");
    let second = actor("second");
    let payee = actor("payee");
    let funder = actor("funder");
    let config = json!({"first":first,"second":second,"payee":payee});
    let protocol: serde_json::Value =
        serde_json::from_str(include_str!("../../../../funded/protocol.json")).unwrap();
    let balance = |app: &App, a: &Addr| app.wrap().query_balance(a, "utest").unwrap().amount;
    let mut invalid = serde_json::Map::new();
    for case in protocol["invalid_open"].as_array().unwrap() {
        let (input, deposit, expected_error) = match case.as_str().unwrap() {
            "zero_amount" => (config.clone(), vec![], "one funded denomination required"),
            "same_approvers" => (
                json!({"first":first,"second":first,"payee":payee}),
                coins(250000u128, "utest"),
                "invalid release configuration",
            ),
            "payee_is_approver" => (
                json!({"first":first,"second":second,"payee":second}),
                coins(250000u128, "utest"),
                "invalid release configuration",
            ),
            other => panic!("unknown configuration case {other}"),
        };
        let before = balance(&app, &funder);
        meter.set(Cost::default());
        let error = app
            .instantiate_contract(id, funder.clone(), &input, &deposit, "invalid", None)
            .unwrap_err();
        assert!(meter.get().total() > 0);
        invalid.insert(
            case.as_str().unwrap().to_string(),
            json!(meter.get().total()),
        );
        assert!(format!("{error:?}").contains(expected_error), "{error:?}");
        assert_eq!(balance(&app, &funder), before);
        assert!(balance(&app, &payee).is_zero());
    }

    let mut rows = Vec::new();
    let mut opens = serde_json::Map::new();
    let mut groups = Vec::new();
    for row in cases.lines().skip(1) {
        let group = row.split(',').next().unwrap();
        if !groups.contains(&group) {
            groups.push(group);
        }
    }
    let mut batches = 0;
    for group in groups {
        let amount = protocol["amounts"][group].as_u64().unwrap() as u128;
        let funds = [coin(amount, "utest")];
        let prior = balance(&app, &payee);
        let start_funder = balance(&app, &funder);
        meter.set(Cost::default());
        let escrow = app
            .instantiate_contract(id, funder.clone(), &config, &funds, group, None)
            .unwrap();
        opens.insert(group.to_string(), json!(meter.get().total()));
        let start: u8 = app.wrap().query_wasm_smart(&escrow, &Empty {}).unwrap();
        assert_eq!(start, 0);
        assert_eq!(balance(&app, &escrow), funds[0].amount);
        assert_eq!(balance(&app, &funder), start_funder - funds[0].amount);
        for row in cases.lines().skip(1) {
            let fields: Vec<_> = row.split(',').collect();
            let [sequence, role, count, accepted, state, paid] = fields[..] else {
                panic!("{row}")
            };
            if sequence != group {
                continue;
            }
            let message: CosmosMsg = WasmMsg::Execute {
                contract_addr: escrow.to_string(),
                msg: to_json_binary(&Empty {}).unwrap(),
                funds: vec![],
            }
            .into();
            let count: usize = count.parse().unwrap();
            meter.set(Cost::default());
            let result = app.execute_multi(actor(role), vec![message; count]);
            let cost = meter.get();
            let gas = cost.total();
            assert!(gas > 0);
            assert_eq!(result.is_ok(), accepted == "1", "{row} {result:?}");
            if let Err(err) = result {
                assert!(
                    format!("{err:?}").contains("approval rejected"),
                    "{row} {err:?}"
                );
            }
            let actual: u8 = app.wrap().query_wasm_smart(&escrow, &Empty {}).unwrap();
            assert_eq!(actual, state.parse::<u8>().unwrap(), "{row}");
            let sent = funds[0].amount * paid.parse::<cosmwasm_std::Uint256>().unwrap();
            let locked = balance(&app, &escrow);
            assert_eq!(locked, funds[0].amount - sent, "{row}");
            assert_eq!(balance(&app, &payee), prior + sent, "{row}");
            assert_eq!(balance(&app, &funder), start_funder - funds[0].amount);
            for name in ["first", "second", "other"] {
                assert!(balance(&app, &actor(name)).is_zero());
            }
            batches += usize::from(count > 1);
            rows.push(json!({"case":row,"gas":gas,"vm_internal":cost.internal,"vm_external":cost.external,"locked_utest":locked,"paid_utest":sent}));
        }
    }
    assert_eq!(rows.len(), cases.lines().skip(1).count());
    let mut report = json!({"target":"CosmWasm VM + MultiTest bank","bytes":bytes,"scenarios":rows.len(),
                           "atomic_batches":batches,"invalid_open_gas":invalid,"open_gas":opens,"rows":rows});
    if opens
        .keys()
        .all(|group| protocol["amounts"][group].as_u64() == Some(250000))
    {
        report["amount_utest"] = json!(250000);
    }
    println!("{report}");
}
