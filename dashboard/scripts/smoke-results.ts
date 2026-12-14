// Smoke test for a running results API: API_BASE_URL=http://localhost:8000 npm run smoke:results
// Every response goes through the same Zod schemas the page uses; the ranked-list checks
// mirror the ranking report's acceptance criteria.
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
      for (const day of [dates[0], dates.at(-1)!]) {
        const list = (await api.getRankedList(stage.stage, roundNumber, day))?.data;
        if (!list) {
          check(false, `${where} ${day}: listed date returns 404`);
          continue;
        }
        const rows = list.rows;
        check(rows.length === 15, `${where} ${day}: ${rows.length} companies, expected 15`);
        check(rows.every((r, i) => r.rank === i + 1), `${where} ${day}: ranks are not 1..${rows.length} in order`);
        check(rows.every((r, i) => i === 0 || rows[i - 1].score >= r.score), `${where} ${day}: not ordered by predicted score`);
        check(new Set(rows.map((r) => r.companyId)).size === rows.length, `${where} ${day}: duplicate company ids`);
        check(rows.filter((r) => r.isTop3).length === 3 && rows.filter((r) => r.isBottom3).length === 3, `${where} ${day}: top/bottom-3 flags`);
        console.log(`  R${summary.round} ${day}: ${rows.length} rows, #1 ${rows[0].instrument} (${rows[0].companyId}) score ${rows[0].score.toFixed(4)}`);
      }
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
