use cosmwasm_std::{Empty, Response};
use cosmwasm_vm::{Storage,call_execute,call_instantiate,call_query,testing::{mock_env,mock_info,mock_instance_with_gas_limit,MockApi}};
use serde_json::{json,Value};
use std::{collections::BTreeMap,env,fs};
fn main() {
    let args:Vec<_>=env::args().collect();
    let code=fs::read(&args[1]).unwrap();
    let mut vm=mock_instance_with_gas_limit(&code,100_000_000_000_000);
    let address=|name:&str| MockApi::default().addr_make(name);
    let init:Response<Empty>=call_instantiate(&mut vm,&mock_env(),&mock_info(&address("issuer"),&[]),b"{}").unwrap().unwrap();
    assert!(init.messages.is_empty());
    let mut state=BTreeMap::new();
    let mut results=Vec::new();
    let cases=fs::read_to_string(&args[2]).unwrap();
    for row in cases.lines().skip(1) {
        let parts:Vec<_>=row.split(',').collect();
        let [op,id,actor,recipient,outcome]=parts[..] else {panic!("invalid fixture")};
        let holder=if recipient=="zero" {String::new()} else {address(recipient)};
        let msg=if op=="issue" {json!({"issue":{"id":id,"holder":holder}})} else {json!({"redeem":{"id":id}})};
        let before=vm.create_gas_report();
        let result=call_execute::<_,_,_,Empty>(&mut vm,&mock_env(),&mock_info(&address(actor),&[]),&serde_json::to_vec(&msg).unwrap()).unwrap();
        let after=vm.create_gas_report();
        assert_eq!(result.is_ok(),outcome=="ok","{row} {result:?}");
        if let cosmwasm_std::ContractResult::Err(message) = &result {
            let expected = if recipient == "zero" { "empty voucher holder" } else { "invalid transition" };
            assert!(message.contains(expected), "{row}: {message}");
        }
        let record=state.entry(id).or_insert((String::new(),0u8));
        if result.is_ok() {
            if op=="issue" {*record=(holder,1);} else {record.1=2;}
        }
        for (id,(holder,status)) in &state {
            let raw=call_query(&mut vm,&mock_env(),&serde_json::to_vec(&json!({"id":id})).unwrap()).unwrap().unwrap();
            assert_eq!(serde_json::from_slice::<Value>(&raw).unwrap(),json!({"state":status,"holder":holder}));
        }
        results.push(json!({"case":row,"gas":before.remaining-after.remaining,"external_gas":after.used_externally-before.used_externally}));
    }
    // Seed the exact format accepted by the previous release, including JSON whitespace.
    // Run after metering so these independent checks do not affect the published gas rows.
    let legacy_key = b"voucher/legacy";
    let alice = address("alice");
    let legacy: Vec<u8> = format!(r#"{{ "state": 1, "holder": "{alice}" }} "#).into_bytes();
    vm.with_storage(|store| { store.set(legacy_key, &legacy).0.unwrap(); Ok(()) }).unwrap();
    let read_legacy = br#"{"id":"legacy"}"#;
    let redeem_legacy = br#"{"redeem":{"id":"legacy"}}"#;
    let raw = call_query(&mut vm,&mock_env(),read_legacy).unwrap().unwrap();
    assert_eq!(serde_json::from_slice::<Value>(&raw).unwrap(), json!({"state":1,"holder":alice}));
    let wrong = call_execute::<_,_,_,Empty>(&mut vm,&mock_env(),&mock_info(&address("bob"),&[]),redeem_legacy).unwrap();
    assert!(wrong.unwrap_err().contains("invalid transition"));
    vm.with_storage(|store| { assert_eq!(store.get(legacy_key).0.unwrap().unwrap(),legacy); Ok(()) }).unwrap();
    call_execute::<_,_,_,Empty>(&mut vm,&mock_env(),&mock_info(&alice,&[]),redeem_legacy).unwrap().unwrap();
    let raw = call_query(&mut vm,&mock_env(),read_legacy).unwrap().unwrap();
    assert_eq!(serde_json::from_slice::<Value>(&raw).unwrap(), json!({"state":2,"holder":alice}));
    let mut encoded = alice.as_bytes().to_vec();
    encoded.push(2);
    vm.with_storage(|store| { assert_eq!(store.get(legacy_key).0.unwrap().unwrap(),encoded); Ok(()) }).unwrap();
    for malformed in [vec![0xff, 1], b"{broken".to_vec()] {
        vm.with_storage(|store| { store.set(legacy_key,&malformed).0.unwrap(); Ok(()) }).unwrap();
        assert!(call_query(&mut vm,&mock_env(),read_legacy).unwrap().is_err());
        assert!(call_execute::<_,_,_,Empty>(&mut vm,&mock_env(),&mock_info(&alice,&[]),redeem_legacy).unwrap().is_err());
        vm.with_storage(|store| { assert_eq!(store.get(legacy_key).0.unwrap().unwrap(),malformed); Ok(()) }).unwrap();
    }
    println!("{}",json!({"bytes":code.len(),"transactions":results}));
}
