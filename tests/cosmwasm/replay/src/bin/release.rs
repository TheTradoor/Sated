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
use std::{env, fs};

type Vm = Instance<MockApi, MockStorage, MockQuerier>;
struct Module(Vec<u8>);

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
        let result = call_instantiate(&mut vm, &env, &info, &msg)
            .map_err(StdError::msg)?
            .into_result()
            .map_err(StdError::msg)?;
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
        let result = call_execute(&mut vm, &env, &info, &msg)
            .map_err(StdError::msg)?
            .into_result()
            .map_err(StdError::msg)?;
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
    let id = app.store_code(Box::new(Module(wasm)));
    let actor = |label: &str| cosmwasm_std::testing::MockApi::default().addr_make(label);
    let first = actor("first");
    let second = actor("second");
    let payee = actor("payee");
    let funder = actor("funder");
    let config = json!({"first":first,"second":second,"payee":payee});
    let funds = [coin(250_000u128, "utest")];
    assert!(app
        .instantiate_contract(id, funder.clone(), &config, &[], "unfunded", None)
        .is_err());
    let duplicated = json!({"first":first,"second":first,"payee":payee});
    assert!(app
        .instantiate_contract(id, funder.clone(), &duplicated, &funds, "duplicate", None)
        .is_err());
    let balance = |app: &App, a: &Addr| app.wrap().query_balance(a, "utest").unwrap().amount;
    let mut checked = 0;
    for group in ["forward", "reverse"] {
        let prior = balance(&app, &payee);
        let escrow = app
            .instantiate_contract(id, funder.clone(), &config, &funds, group, None)
            .unwrap();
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
            let result = app.execute_multi(actor(role), vec![message; count.parse().unwrap()]);
            assert_eq!(result.is_ok(), accepted == "1", "{row} {result:?}");
            let actual: u8 = app.wrap().query_wasm_smart(&escrow, &Empty {}).unwrap();
            assert_eq!(actual, state.parse::<u8>().unwrap(), "{row}");
            let sent = funds[0].amount * paid.parse::<cosmwasm_std::Uint256>().unwrap();
            assert_eq!(balance(&app, &escrow), funds[0].amount - sent, "{row}");
            assert_eq!(balance(&app, &payee), prior + sent, "{row}");
            checked += 1;
        }
    }
    assert_eq!(checked, cases.lines().skip(1).count());
    println!(
        "{}",
        json!({"target":"CosmWasm VM + MultiTest bank","scenarios":checked,"amount_utest":250000,"atomic_batches":3})
    );
}
