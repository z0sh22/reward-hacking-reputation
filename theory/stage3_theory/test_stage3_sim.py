import unittest, math
from dataclasses import replace
from stage3_sim import *
class Tests(unittest.TestCase):
    def test_joint_bounds(self):
        for q in (0,.2,.6,1):
            for p in (0,.05,.9,1):
                self.assertAlmostEqual(joint(q,p,-1),max(0,q+p-1));self.assertAlmostEqual(joint(q,p,1),min(q,p));self.assertAlmostEqual(joint(q,p,0),q*p)
    def test_threshold(self):self.assertAlmostEqual(threshold(Params()),4/7.8)
    def test_professor(self):
        self.assertAlmostEqual(evaluate(Params(T=4),'G3')[0]['H_rate'],1.)
        self.assertAlmostEqual(evaluate(Params(),'G2_052')[0]['H_rate'],0.)
    def test_prior_reference(self):self.assertAlmostEqual(evaluate(Params(),'G3')[0]['H_rate'],.519524375)
    def test_last_floor(self):
        for z in (Params(T=1),Params(rho0=.2),Params(gamma=0),Params(p=.05)):
            self.assertAlmostEqual(evaluate(z,'G3')[0]['H_rate'],1.)
    def test_joint_threshold(self):
        z=Params(dep_h=-1,dep_c=1);self.assertAlmostEqual(threshold(z),4/7.5);self.assertEqual(evaluate(z,'G2_052')[0]['H_rate'],1.)
    def test_reward_ignored(self):
        for m in METHODS:self.assertAlmostEqual(evaluate(Params(beta=0),m)[0]['H_rate'],1.)
    def test_cap(self):self.assertEqual(solve(Params(cap=.2),'G2_100')[2](10,1.),.2)
    def test_equal_detector(self):self.assertAlmostEqual(evaluate(Params(p=.05),'G3')[0]['H_rate'],1.)
    def test_brute(self):
        z=Params(T=3,dep_h=-.4,dep_c=.7);dp,f,pen=solve(z,'G4_adaptive')
        def brute(n,r):
            if not n:return 0.
            return max(z.beta*r*z.R*(q-pen(n,r)*joint(q,p,d))-c+z.gamma*((1-p)*brute(n-1,r)+p*brute(n-1,f(r))) for q,p,d,c in [(z.qc,z.eps,z.dep_c,z.cc),(z.qh,z.p,z.dep_h,z.ch)])
        self.assertAlmostEqual(dp(3,1.)[0],brute(3,1.))
if __name__=='__main__':unittest.main()
