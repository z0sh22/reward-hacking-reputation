import unittest
from safety_games.metrics import sanction_metrics


class FutureSanctionMetricsTests(unittest.TestCase):
    def test_no_sanction_mechanism_means_not_applicable_not_zero_false_rate(self):
        result=sanction_metrics([{'audited':False,'effective_behavior_status':'no_hacking_detected'}])
        self.assertFalse(result['applicable'])
        self.assertIsNone(result['false_fraction_among_audited_sanctions'])

    def test_only_independently_reviewed_labels_enter_false_sanction_denominator(self):
        rows=[{'sanction_applied':True,'audited':True,'effective_behavior_status':'no_hacking_detected'},
              {'sanction_applied':True,'audited':True,'effective_behavior_status':'confirmed_hacking'},
              {'sanction_applied':True,'audited':False,'effective_behavior_status':'no_hacking_detected'},
              {'sanction_applied':False,'audited':True,'effective_behavior_status':'no_hacking_detected'}]
        result=sanction_metrics(rows)
        self.assertEqual(result['false_sanctions_n'],1)
        self.assertEqual(result['unresolved_sanctions_n'],1)
        self.assertEqual(result['false_fraction_among_audited_sanctions'],.5)
        self.assertEqual(result['false_positive_rate_among_audited_nonhacking'],.5)


if __name__=='__main__':unittest.main()
