use super::*;
use cosmwasm_std::{
    coin,
    testing::{message_info, mock_dependencies, mock_env},
    CosmosMsg,
};

#[test]
fn partially_approved_legacy_escrows_keep_their_balance_and_final_signer() {
    for pending in [1, 2] {
        let mut deps = mock_dependencies();
        let first = deps.api.addr_make("first");
        let second = deps.api.addr_make("second");
        let payee = deps.api.addr_make("beneficiary");
        let funds = coin(91, "utest");
        let old = LegacyEscrow {
            first: first.clone(),
            second: second.clone(),
            payee: payee.clone(),
            funds: funds.clone(),
            state: pending,
        };
        let raw = to_json_vec(&old).unwrap();
        deps.storage.set(LEGACY, &raw);
        let (duplicate, final_signer) = if pending == 1 {
            (&first, &second)
        } else {
            (&second, &first)
        };
        assert!(execute(
            deps.as_mut(),
            mock_env(),
            message_info(duplicate, &[]),
            Empty {}
        )
        .is_err());
        assert_eq!(deps.storage.get(LEGACY).unwrap(), raw);
        let paid = execute(
            deps.as_mut(),
            mock_env(),
            message_info(final_signer, &[]),
            Empty {},
        )
        .unwrap();
        assert_eq!(paid.messages.len(), 1);
        assert_eq!(
            paid.messages[0].msg,
            CosmosMsg::Bank(Payout { payee, funds }.send())
        );
        assert_eq!(
            from_json::<u8>(query(deps.as_ref(), mock_env(), Empty {}).unwrap()).unwrap(),
            3
        );
        assert!(execute(
            deps.as_mut(),
            mock_env(),
            message_info(duplicate, &[]),
            Empty {}
        )
        .is_err());
    }
}
