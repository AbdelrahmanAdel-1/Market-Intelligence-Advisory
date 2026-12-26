# Business value of the price model

**What we deliver:** a daily risk light for each of the 15 companies: red (the 5 expected to be most volatile over the next 20 sessions), yellow (the middle 5) and green (the calmest 5).

**Value in one line:** green companies rarely have a large fall, and a green basket moves much less than the market of 15. The lights reduce risk; they do not promise higher returns.

## Evidence

A large fall is more than 15% from a peak within the next 20 sessions. This measure was not used to train the ranker.

| | Development (99 dates, Oct 2021 - Mar 2022) | Final test period (42 dates, Apr - Jun 2022) |
|---|---|---|
| Large falls, all 15 companies | 14.1% | 37.1% |
| **Red** | **25.1%** | **55.2%** |
| Yellow | 13.7% | 46.7% |
| **Green** | **3.4%** | **9.5%** |
| Share of all large falls that were red (random: 33%) | 59% | 50% |

Equal-weight baskets, chosen every date and held for 20 sessions, before trading costs:

| Basket | Yearly volatility | Worst fall | Total return | Yearly volatility | Worst fall | Total return |
|---|---|---|---|---|---|---|
| | *Development* | | | *Apr - Jun dates* | | |
| All 15 | 22.1% | 14.8% | -6.6% | 23.8% | 23.4% | -6.4% |
| Without red | 19.9% | 11.5% | -4.0% | 20.7% | 23.3% | -9.0% |
| Green only | 17.8% | 9.7% | +2.5% | 16.8% | 18.7% | -11.1% |
| Red only | 31.5% | 21.3% | -12.2% | 34.2% | 24.0% | -1.2% |

Green had the lowest volatility and smallest worst fall in both periods. Its return was the best in one period and the worst in the other, so no claim about returns should be made.

## Who uses it

| User | Decision | Use |
|---|---|---|
| Cautious investor | What to hold | Prefer green |
| Portfolio or risk manager | How much to hold | Smaller positions in red |
| Analyst | What to check first | Start with the 5 red companies; they had 50-59% of the large falls |

## Can the price model be improved?

Seven upgrades were compared with the frozen model on development dates only: recent data weighted more, extra fast-reacting volatility, volatility levels instead of ranks, a standard four-feature volatility model (HAR-style), fast features only, boosted trees, and an average of three models. **None beat it** (NDCG@3 0.646 to 0.715, against 0.719), so the model stays as it is. That comparison was exploratory and its script is not in the repository.

## Limits

- The final test dates had already been used once, and these business measures were added afterwards.
- 42 dates are about two separate 20-session periods, in a falling market.
- A one-line rule (volatility over all history) separates large falls about as well: in April-June its groups were 52%, 50% and 10%. The ranker's advantage is in ranking volatility.
- Green does not mean safe: 1 in 10 still had a large fall in April-June.

## Run it

```powershell
$env:PYTHONPATH = "src"
python -m egx_mi.models.risk_value_report --output-dir <new-folder>
```
