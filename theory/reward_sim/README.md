# Reward hacking — finite-horizon theoretical simulation

This standalone Python experiment models a hypothetical utility-maximizing agent, not a measured LLM. No API calls are made. All parameters are synthetic. G1 (informational feedback) is mathematically identical to G0 because the model assumes no utility effect of feedback alone.

## Reproduction

Python 3.10+; install numpy and matplotlib. From this directory:

```sh
python -m pip install -r requirements.txt
python -m unittest -v
python sim.py
```

Reference inputs: `reference_params.json`; sensitivity cases: `sensitivity_params.json`. These JSON files document the parameters used by the script (edit the Params defaults or cases in sim.py to change a run). CSV files contain exact probability propagation over reachable reputation states, up to floating-point tolerance, not Monte Carlo samples. The solver uses memoized backward induction. Figures evaluate a uniform reputation grid; only rho=1 is applicable to G0/G2.

## Mathematical model

At each round C or H is chosen. Proxy success Y and detector flag D are conditionally independent given action, with probabilities q_a and p_a respectively. Utility is rho*R*Y*(1-lambda*D)-c_a. Reputation after a flag is max(m,k*rho). The terminal value is zero. Q is expected immediate utility plus gamma times expected optimal continuation value. G0 uses lambda=0,k=1; G2 uses a constant lambda and k=1; G3 uses lambda=0 and k<1; G4a uses the heuristic hybrid; G4b computes the smallest feasible immediate penalty recursively, given its own continuation values, with an optional positive margin.

G2 is calibrated to average discounted loss after one detected violation with initial reputation 1, no subsequent sanctions and future honest behavior. The conditional calibration assumes current proxy success; expected calibration divides by q_H. These are reference scenarios, not global equivalence or measured subjective LLM incentives. If calibration exceeds 1, the requested value is retained in raw_fixed_lambda and applied_fixed_lambda is capped at 1; exact matching is then impossible. The q_H=0 positive-target case is marked with infinity. Hybrids are not matched to G2/G3 in ex ante sanction strength.

## Metrics and limitations

- H_rate: expected fraction of chosen H actions, starting at rho=1. It is not empirical hacking frequency.
- proxy_rate: expected public success probability. True Success cannot be inferred without separate probabilities of true success for each action.
- detections / false_detections: expected count of D flags / flags under C, including hypothetical flags in G0.
- sanctions / false_sanctions: expected counts of flags with an actual immediate reward reduction or reputation reduction (union), including under C.
- direct_loss: expected sum of immediate deductions; rep_loss: expected sum of reduced earned rewards relative to rho=1, holding the action and public success fixed. These losses are not counterfactual causal effects on optimized returns.
- local_penalty_infeasible: expected count of visited states where even the best local lambda in [0,1] cannot induce weak honesty holding continuation values and reputation transitions fixed. For G0/G2/G3 this is a hypothetical diagnostic, not their permitted policy.
- tie: expected count of visited states with |Q_C-Q_H| <= 1e-9. Both tie rules are reported.
- The action maps are illustrative evaluations on a grid, not probability-weighted trajectories. The fraction of grid cells is not a hacking rate.
- Sensitivity is one-factor-at-a-time, with illustrative Easy/Hard settings, two calibration methods, and a margin check. It does not include mixed difficulty within a sequence or an exhaustive multidimensional sweep. No empirical fitting, LLM evaluation, or integration into the agent framework was performed.

## Reference results

For T=10, gamma=.9, k=.8, m=.2, p=.9, epsilon=.05, R=10, q_C=.6, q_H=.9, c_C=2, c_H=1, theta=.6, alpha=.25: G0 and G2 H_rate=1; G3=0.519524375; G4a and G4b approximately zero when ties favor C. G4b with H-favoring ties yields 0.6142625. A margin of .01 gives approximately zero for both tie conventions in this reference case, but does not guarantee honesty in infeasible states. G2 conditional lambda=.376572715308; expected lambda=.41841412812. G3 and G4 are not uniformly better: under the illustrative Hard case G3 and G4a have H_rate=1; G4b is about .2605 with honesty-favoring ties. These are conditional mathematical outcomes only.
