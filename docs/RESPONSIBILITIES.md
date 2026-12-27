# Owner and responsibilities

Read on 2026-12-27 from the `main` branch at the given commits. This is a map for the next tasks, not a contract.

## Owner

`wellmanifest/opportunity-lifecycle` was created on 2026-12-27 with the approval of the owner. No other repository of the
`wellmanifest` organization has "opportunity" in its name, and no README in the local copies describes this subject. Before that date the
address answered 404, which only says that nothing was visible there.

## What this standard may own

- The dimensions of an option and the values each dimension can take.
- The result of comparing two values: compatible, inconsistent or not reviewed, each with a reason. "Not reviewed" never
  means excluded.
- The states of an opportunity and the evidence that each change of state needs.

## What it reuses

| Need | Owner | Commit | Rule here |
|---|---|---|---|
| Something unknown, a hypothesis, the evidence that settles it | `wellmanifest/urg` | a8c7257 | Refer to a gap. Do not define a second record of uncertainty. |
| "These two add to each other" | `wellmanifest/complementarity` | 5839dd2 | Refer to a relation. Without a trial it stays `unknown`. |
| The trial itself | `semcod/complementarity` | not public | Run there. |
| Allowed or not allowed | `wellmanifest/policy-dsl` | e821a2e | A score never replaces a decision of the policy. |
| The order of work and its signals | `wellmanifest/priority` | 8c57cde | Give readings to it. Do not define another ranking. |
| Technical contradictions | `wellmanifest/triz` | af68707 | Refer to a case. |
| Published prices | `subactor/offer`, under `wellmanifest/offer` | 19ab6fd | Refer to them. Never copy a price. |
| An offer to one client and its acceptance | a separate project, not public | not public | An accepted offer is evidence. An estimate is not. |
| What happened and when | `uritime/urtlog` | 3fcf4f6 | Refer to an event. |
| Doing the next step | `uritime/urireactor` | 16591d4 | This standard starts nothing. |

## Limits of authority

- No record of this standard is a permission, an order, an offer or a payment.
- An estimate names its method, its range and the event it is about. Without data the value is `unknown`.
- Demand, a payment or a partner is a fact only with a reference to its evidence.

## Still open

- A reading of `priority` is one number or `null`, never a range. ol-03 must keep the range here and say which number it
  passes on.
- `wellmanifest/complementarity` still calls its own purpose unconfirmed, so ol-04 must pin a revision.
