# Free-value acquisition and settlement

An acquisition record tracks whether a bounded free deliverable leads to verified, paid orders with positive net contribution after acquisition cost. It contacts nobody, spends no money, and grants no execution authority.

- Contract: [`opportunity-acquisition.schema.json`](../schemas/opportunity-acquisition.schema.json)
- Example with synthetic data: [`bicycle-acquisition.json`](../examples/bicycle-acquisition.json)

## Channel authorization and rights

Every cohort names its channel, authorization state (`allowed`, `prohibited`, or `unknown`), and terms reference. A state other than `unknown` requires non-null `terms`. Automated outreach (`autoOutreach`) and automatic budget scaling (`autoScaleBudget`) are prohibited by schema (`const: false`).

A free deliverable declares:

- `promise`, `maxIterations`, `maxCostPerAttempt`, and `budgetCap` (net, in `unit`).
- `truthfulFraming`: must be `true` (no fake scarcity, fabricated grants, or deceptive "free" promises).
- `rightsAndConsent`: `dataRights` (`verified`, `unknown`, `missing`) and `contactConsent` (`explicit_opt_in`, `unknown`, `missing`), requiring `evidence` whenever verified or explicitly opted in.
- `motivationAxes`: factual buyer motivations (`loss_prevention`, `assurance`, `convenience`, `opportunity`, `autonomy`, `status_identity`).

## Economics (exact net arithmetic)

All calculations run with exact `Fraction` arithmetic on string decimals and round only for display (`0.01` for currency, `0.0001` for conversion rate, `ROUND_HALF_UP`).

- `totalSpend = campaignCost + freeAttemptCost + qualificationCost`.
- Must satisfy `totalSpend <= budgetCap`, and if `attempts.count > 0`, `freeAttemptCost / attempts.count <= maxCostPerAttempt`. If `attempts.count == 0`, `freeAttemptCost` must be `0`.
- Only conversions with `status == "paid"` and `attribution == "verified"` count toward paid customers. `ambiguous`, `unattributed`, `refunded`, `cancelled`, `demo`, and `pending` conversions are counted separately and never enter revenue or CAC.
- Duplicate `(offerRef, offerRevision, customerId)` paid conversions inside the same cohort are rejected (`OPL-405`). Repeat purchases by the same customer across distinct offer revisions are deduplicated in `uniquePaidCustomers`.
- When `uniquePaidCustomers == 0`, `cac` is `null` (never `0`), `sunkSpend` equals `totalSpend`, and `breakEven` is `"unknown"`.
- When `uniquePaidCustomers > 0`:
  - `cac = totalSpend / uniquePaidCustomers`.
  - `sunkSpend = "0.00"`.
  - `conversionRate = uniquePaidCustomers / attempts.count` (or `null` when `attempts.count == 0`).
  - For each verified paid conversion, if any of the 7 cost fields (`fulfillment`, `logistics`, `humanMinutes`, `humanRatePerHour`, `aiCost`, `commissionAndPaymentFee`, `reworkReserve`) is `null`, margin and break-even stay `null` / `"unknown"` (`critical_cost_unknown`).
  - Otherwise `humanCost = (humanMinutes / 60) * humanRatePerHour`, `unitCost = fulfillment + logistics + humanCost + aiCost + commissionAndPaymentFee + reworkReserve`, and `unitMargin = revenueNet - unitCost`.
  - `realizedMarginPerCustomer = sum(unitMargin) / uniquePaidCustomers`.
  - `netContributionPerCustomer = realizedMarginPerCustomer - cac`.
  - `minimumFloorPrice = avgUnitCost + cac + targetContribution`.
  - Break-even compares `conversionRate * realizedMarginPerCustomer > totalSpend / attempts.count` (`above_break_even` vs `below_break_even`).

## Client calibration, supply, and quality gates

- `clientCalibration` tracks four factual axes (`problemAndGapAwareness`, `evidenceCalibration`, `verificationReadiness`, and `budgetAndUrgencyConfirmed`). There is no personality score. Any `"refused"` axis blocks the cohort; unconfirmed budget holds it.
- `supplyReadiness` tracks confirmed makers (at least 1 confirmed maker, or 2 when `requiresAlternativeMaker` is `true`) and measured quality matching the revision. `measured: true` requires non-null `evidence` (`OPL-406`).

## Cohort status

| Status | Rule |
|---|---|
| `blocked` | Channel `prohibited`, data rights or contact consent `missing`, or any of `client_evidence_refused`, `cac_exceeds_limit`, `below_break_even`, `margin_below_target`. |
| `hold` | Not blocked, but at least one blocking reason remains (for example `no_verified_paid_customer`, `critical_cost_unknown`, `budget_not_confirmed`, `missing_alternative_maker`, `quality_unverified`, or `open_gaps`). |
| `economically_admissible` | Zero blocking reasons. Never grants execution, outreach, or payment authority. |

## Use

```bash
python3 standard/acquisition_check.py examples/bicycle-acquisition.json
```

Pass `--previous old.json` to enforce revision increment on changed content (`OPL-007`).

| Code | Refused because |
|---|---|
| OPL-401 | The file does not match the schema (including `executionAuthorized: true`, `autoOutreach: true`, `autoScaleBudget: true`, or extra keys). |
| OPL-402 | Duplicate cohort, conversion, or maker id. |
| OPL-403 | Missing channel terms or missing evidence for verified rights / explicit opt-in consent. |
| OPL-404 | Deceptive framing, spend above `budgetCap`, free attempt cost above `maxCostPerAttempt`, or positive free attempt cost with zero attempts. |
| OPL-405 | Paid conversion missing `receipt`/`revenueNet`/`daysToCash`, or duplicate `(offerRef, offerRevision, customerId)` paid entry. |
| OPL-406 | `qualityCheck.measured` is `true` without `evidence`. |
| OPL-007 | The content changed without the next revision. |

## Not covered

- The check does not contact external channels, verify bank receipts, or inspect physical goods.
- It grants no legal, tax, pricing, outreach, or payment execution authority (`executionAuthorized: false`).
