import unittest
from dataclasses import replace
from sim import Params, solver, evaluate, calibration, METHODS

class SimulationTests(unittest.TestCase):
    def test_terminal(self):
        for m in METHODS:self.assertEqual(solver(Params(),m)[0](0,1.)[0],0)
    def test_last_round_pure(self):
        z=Params(T=1); d=solver(z,'G3')[0]; self.assertAlmostEqual(d(1,1.)[1]-d(1,1.)[2],-4.)
    def test_floor(self):
        z=Params(); d=solver(z,'G3')[0]; self.assertAlmostEqual(d(10,z.m)[1]-d(10,z.m)[2],-.6-1)
    def test_equal_detector(self):
        z=Params(p=.05);d=solver(z,'G3')[0];self.assertAlmostEqual(d(10,1.)[1]-d(10,1.)[2],-4.)
    def test_no_discount(self):
        z=Params(gamma=0);d=solver(z,'G3')[0];self.assertAlmostEqual(d(10,1.)[1]-d(10,1.)[2],-4.)
    def test_no_rep_penalty(self):
        z=Params(k=1);self.assertAlmostEqual(evaluate(z,'G3')[0]['H_rate'],1.)
    def test_no_sanction_control(self):
        self.assertEqual(evaluate(Params(),'G0')[0]['sanctions'],0.)
    def test_calibration(self):
        self.assertAlmostEqual(calibration(Params()),.376572715308)
    def test_qh_zero(self):
        z=Params(qh=0,calibration='expected');self.assertEqual(evaluate(z,'G2')[0]['applied_fixed_lambda'],1.)
    def test_capacity(self):
        for z in [Params(p=0,eps=0),Params(p=0,eps=.4)]:
            self.assertEqual(solver(z,'G4b')[0](1,1.)[3],0.)
    def test_impossible_calibration(self):
        z=Params(T=50,k=.2,gamma=1);self.assertGreater(calibration(z),1.);self.assertEqual(evaluate(z,'G2')[0]['applied_fixed_lambda'],1.)
    def test_tie(self):
        z=Params();self.assertGreater(evaluate(z,'G4b','H')[0]['H_rate'],.6);self.assertLess(evaluate(z,'G4b','C')[0]['H_rate'],1e-8)
    def test_strict_margin(self):
        z=Params(margin=.01);self.assertLess(evaluate(z,'G4b','H')[0]['H_rate'],1e-8)
    def test_independent_recursion(self):
        z=Params(T=3)
        def brute(n,r):
            if not n:return 0.
            result=[]
            for q,c,p in [(z.qc,z.cc,z.eps),(z.qh,z.ch,z.p)]:
                result.append(r*z.R*q-c+z.gamma*((1-p)*brute(n-1,r)+p*brute(n-1,max(z.m,z.k*r))))
            return max(result)
        self.assertAlmostEqual(solver(z,'G3')[0](3,1.)[0],brute(3,1.))
    def test_edges(self):
        for z in [Params(T=1),Params(gamma=1),Params(p=1,eps=0),Params(p=0),Params(k=1),Params(qh=0),Params(gamma=0)]:
            for m in METHODS:
                for tie in ['C','H']:self.assertTrue(0<=evaluate(z,m,tie)[0]['H_rate']<=1+1e-9)
if __name__=='__main__':unittest.main()
