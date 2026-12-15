// Smoke test for a running results API: API_BASE_URL=http://localhost:8000 npm run smoke:results
// Every response goes through the same Zod schemas the page uses. For every ranking date of every
// round it checks: 15 companies with distinct EGXCO_ ids, ranks 1..15 in descending score order
// (equal scores ordered by instrument), and top/bottom-3 flags on exactly ranks 1-3 and 13-15.
import { httpResults as api } from "../lib/data/adapters/http";

const problems: string[] = [];
const check = (ok: boolean, message: string) => {
  if (!ok) problems.push(message);
};

async function main() {
  const results = (await api.getRankingResults()).data;
  check(results.stages.length > 0, "no stages loaded");
  for (const stage of results.stages) {
    console.log(`${stage.stage}: ${stage.rounds.length} rounds, report ${stage.reportVersion}${stage.mean ? ", with mean row" : ""}`);
    for (const summary of stage.rounds) {
      const where = `${stage.stage} R${summary.round}`;
      if (summary.round == null) {
        check(false, `${stage.stage}: a round row has no round number`);
        continue;
      }
      const roundNumber = summary.round;
      const round = await api.getRankingRound(stage.stage, roundNumber);
      if (!round) {
        check(false, `${where}: round listed but returns 404`);
        continue;
      }
      const { dates, daily } = round.data;
      check(dates.length === summary.nDates, `${where}: ${dates.length} dates, summary says ${summary.nDates}`);
      check(daily.map((d) => d.date).join() === dates.join(), `${where}: daily metric dates differ from ranked-list dates`);
      let checked = 0;
      for (const day of dates) {
        const list = (await api.getRankedList(stage.stage, roundNumber, day))?.data;
        if (!list) {
          check(false, `${where} ${day}: listed date returns 404`);
          continue;
        }
        const rows = list.rows;
        check(rows.length === 15, `${where} ${day}: ${rows.length} companies, expected 15`);
        check(rows.every((r, i) => r.rank === i + 1), `${where} ${day}: ranks are not 1..${rows.length} in order`);
        check(
          rows.every((r, i) => i === 0 || rows[i - 1].score > r.score || (rows[i - 1].score === r.score && rows[i - 1].instrument < r.instrument)),
          `${where} ${day}: not ordered by score, then instrument`,
        );
        check(new Set(rows.map((r) => r.companyId)).size === rows.length, `${where} ${day}: duplicate company ids`);
        check(rows.every((r) => r.companyId.startsWith("EGXCO_")), `${where} ${day}: a company id is not EGXCO_<...>`);
        check(rows.every((r) => r.isTop3 === r.rank <= 3 && r.isBottom3 === r.rank > rows.length - 3), `${where} ${day}: top/bottom-3 flags`);
        checked += 1;
      }
      console.log(`  R${summary.round}: ${checked} of ${dates.length} dates checked`);
    }
  }
  if (problems.length) {
    console.error(`\n${problems.length} problem(s):\n- ${problems.join("\n- ")}`);
    process.exit(1);
  }
  console.log("\nresults API OK");
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
