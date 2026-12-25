// How the live site is doing: bots, money and failures of the last days. It only reads.
import { execFileSync } from "node:child_process";

const DATABASE = "0e899ce6-dead-47a3-bbfe-2b01db456a13";
const SQL = `
  SELECT since FROM pause;
  SELECT day, count(*) AS requests, sum(dollars) AS dollars, sum(settled = 0) AS open
    FROM requests GROUP BY day ORDER BY day DESC LIMIT 7;
  SELECT day, count(*) AS bots, count(DISTINCT visitor) AS visitors, sum(improvements) AS improvements
    FROM bots GROUP BY day ORDER BY day DESC LIMIT 7;
  SELECT (SELECT count(*) FROM bots) AS bots, (SELECT coalesce(sum(dollars), 0) FROM requests) AS dollars;
`;

const output = execFileSync("npx", ["cf", "d1", "query", DATABASE, "--quiet", "--sql", SQL], { encoding: "utf8" });
const [pause, requests, bots, [total]] = JSON.parse(output).map(({ results }) => results);

console.log(pause.length ? `New bots are OFF since ${pause[0].since} UTC.` : "New bots are on.");
const days = [...new Set([...requests, ...bots].map(({ day }) => day))].sort().reverse().slice(0, 7);
if (days.length) {
  console.table(
    Object.fromEntries(
      days.map((day) => {
        const asked = requests.find((row) => row.day === day);
        const made = bots.find((row) => row.day === day);
        return [
          day,
          {
            "bots made": made?.bots ?? 0,
            "by visitors": made?.visitors ?? 0,
            improvements: made?.improvements ?? 0, // of bots made that day
            requests: asked?.requests ?? 0,
            dollars: (asked?.dollars ?? 0).toFixed(4),
            "price unknown": asked?.open ?? 0, // the answer broke off, or is still being written
          },
        ];
      }),
    ),
  );
}
console.log(`In total: ${total.bots} bots for $${total.dollars.toFixed(4)}. Days are in UTC.`);
