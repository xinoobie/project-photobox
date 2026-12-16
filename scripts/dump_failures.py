import re
txt = open('D:/PERCODINGAN AI/Xinoobie-Photobooth/scripts/full_after_d31.txt', encoding='utf-8').read()
tests = ["test_valid_webhook_accepts_and_grants_entitlement",
         "test_amount_mismatch_quarantines_no_state_change",
         "test_currency_mismatch_quarantines_no_change",
         "test_wrong_order_reference_rejected_no_txn",
         "test_provider_txn_id_mismatch_quarantines"]
for t in tests:
    i = txt.find(t + " FAILED")
    j = txt.find("short test summary", i)
    seg = txt[i:i+3000]
    err_idx = seg.find("Error:")
    err_idx2 = seg.find("AssertionError")
    print("="*110)
    print(t)
    start = err_idx2 if err_idx2 > 0 else err_idx
    print(seg[max(0,start-1800):start+1500])
