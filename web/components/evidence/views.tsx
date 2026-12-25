"use client";

// One view per kind of evidence the service returns. Every amount is the service's own string; the
// sentences only put its values side by side, and nothing here works a figure out.
import { ChevronRight } from "lucide-react";
import type {
  ConversionEvidence,
  CreditEvidence,
  DividendsEvidence,
  FigureEvidence,
  LedgerEntryEvidence,
  LedgerEvidence,
  MatchEvidence,
  ReconEvidence,
  ReconItem,
  ReconLineEvidence,
  Rule,
  Source,
  TaxEvidence,
} from "@/lib/api";
import { formatDate, formatInr, isNegative, isPositive, plainNumber, plural, roundDecimal, WAITING } from "@/lib/format";
import { Amount, AwaitingBadge, Badge, Notice } from "../common/ui";
import { dividendLines, OWN_ROW } from "@/lib/evidence";
import { confirmedText } from "@/lib/rules";
import { placeText } from "./Source";

export type Open = (next: { level: "record"; id: string; label: string } | { level: "source"; label: string; lines: SourceItem[]; rate?: RateItem; note?: string }) => void;
export type SourceItem = { title: string; source: Source };
export type RateItem = { file: string; row: number; date: string; value: string };

export function RuleLine({ rules, awaiting }: { rules: Rule[]; awaiting: boolean }) {
  return (
    <div className="row">
      {rules.map((rule) => (
        <Badge key={rule.id} code title={rule.basis ? `${rule.id} ${rule.version}: ${rule.basis}` : `${rule.id} ${rule.version}`}>
          {rule.id} {rule.version}
        </Badge>
      ))}
      {awaiting ? <AwaitingBadge /> : <Badge tone="good">CA confirmed</Badge>}
      {rules
        .filter((rule) => rule.confirmed_by)
        .map((rule) => (
          <span key={`by-${rule.id}`} className="small muted">
            {rules.length > 1 ? `${rule.id}: ` : ""}
            {confirmedText(rule)}
          </span>
        ))}
      {rules
        .filter((rule) => rule.basis)
        .map((rule) => (
          <span key={`basis-${rule.id}`} className="small faint">
            {rule.basis}
          </span>
        ))}
    </div>
  );
}

function ValueHead({ label, amount, rules, awaiting }: { label: string; amount: string | null; rules: Rule[]; awaiting: boolean }) {
  return (
    <div className="stack" style={{ gap: 8 }}>
      <div className="spread">
        <span className="muted">{label}</span>
        <span className="figure-amount" style={{ fontSize: 20 }}>
          <Amount value={amount} />
        </span>
      </div>
      <RuleLine rules={rules} awaiting={awaiting} />
    </div>
  );
}

function PickRow({ children, onOpen, label }: { children: React.ReactNode; onOpen: () => void; label: string }) {
  return (
    <tr
      className="pick"
      tabIndex={0}
      aria-label={label}
      onClick={onOpen}
      onKeyDown={(event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          onOpen();
        }
      }}
    >
      {children}
      <td className="num" aria-hidden="true">
        <ChevronRight size={14} className="faint" />
      </td>
    </tr>
  );
}

// "NFO | OPT | NIFTY | …": the engine's instrument key with room to wrap between its parts.
const readableKey = (key: string) => key.split("|").join(" | ");

const sameDecimal = (a: string, b: string) => JSON.stringify(roundDecimal(a, 2)) === JSON.stringify(roundDecimal(b, 2));
const isZero = (value: string) => !isPositive(value) && !isNegative(value);

// F&O and equity: the closed quantities behind a figure, oldest closing first.
export function FigureView({ body, open }: { body: FigureEvidence; open: Open }) {
  return (
    <>
      <ValueHead label={body.value.label} amount={body.value.amount} rules={[body.rule]} awaiting={body.awaiting_ca_confirmation} />
      <p className="small muted">
        {plural(body.matches.length, "closed quantity", "closed quantities")}, matched first in, first out, oldest closing first. Choose
        one to see its two trades.
      </p>
      {body.matches.length === 0 ? (
        <p className="small faint">No closed quantity adds to this figure.</p>
      ) : (
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>Instrument</th>
                <th className="num">Quantity</th>
                <th>Bought</th>
                <th>Sold</th>
                <th>Term</th>
                <th className="num">Profit or loss</th>
                <th aria-hidden="true" />
              </tr>
            </thead>
            <tbody>
              {body.matches.map((match, index) => (
                <PickRow
                  key={match.id}
                  label={`${match.instrument_key}, ${match.quantity} closed`}
                  onOpen={() => open({ level: "record", id: body.next[index], label: `${match.instrument_key}, ${match.quantity} closed` })}
                >
                  <td className="mono tiny" title={match.instrument_key} style={{ minWidth: "14ch" }}>
                    {readableKey(match.instrument_key)}
                  </td>
                  <td className="num">{match.quantity}</td>
                  <td className="tiny">
                    {formatDate(match.buy.date)} at {plainNumber(match.buy.price)}
                  </td>
                  <td className="tiny">
                    {formatDate(match.sell.date)} at {plainNumber(match.sell.price)}
                  </td>
                  <td className="tiny">{match.term ? `${match.term}-term, ${match.holding_days} days` : "Business income"}</td>
                  <td className="num">
                    <Amount value={match.pnl} />
                  </td>
                </PickRow>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

export function MatchView({ body, open }: { body: MatchEvidence; open: Open }) {
  const { match } = body;
  return (
    <>
      <ValueHead label={body.value.label} amount={body.value.amount} rules={[body.rule]} awaiting={body.awaiting_ca_confirmation} />
      <dl className="meta-grid">
        <div>
          <dt>Instrument</dt>
          <dd className="mono">{match.instrument_key}</dd>
        </div>
        <div>
          <dt>Quantity closed</dt>
          <dd>{match.quantity}</dd>
        </div>
        <div>
          <dt>Opened by</dt>
          <dd>{match.opened_by === "SELL" ? "a sale (short)" : "a purchase"}</dd>
        </div>
        <div>
          <dt>Treatment</dt>
          <dd>{match.term ? `${match.term}-term capital gain, held ${match.holding_days} days` : "Business income, not a capital gain"}</dd>
        </div>
      </dl>
      <div className="formula">
        ({plainNumber(match.sell.price)} sold − {plainNumber(match.buy.price)} bought) × {match.quantity} = {match.pnl}
        <span className="faint"> · shown to the paisa: {formatInr(match.pnl)}</span>
      </div>
      <h3 style={{ fontSize: 14 }}>The two trades</h3>
      <ul className="files" style={{ marginTop: 0 }}>
        {body.trades.map((item) => (
          <li key={item.trade.id} style={{ gridTemplateColumns: "minmax(0, 1fr) auto" }}>
            <div className="stack" style={{ gap: 2 }}>
              <span>
                <Badge tone={item.trade.side === "BUY" ? "info" : "accent"}>{item.trade.side === "BUY" ? "Bought" : "Sold"}</Badge>{" "}
                <span className="mono small">trade {item.trade.trade_id}</span>
              </span>
              <span className="tiny faint">
                {String(item.trade.trade_date ?? "")} · {String(item.trade.quantity ?? "")} at {plainNumber(String(item.trade.price ?? ""))} ·{" "}
                {item.source.file}, {placeText(item.source)}
              </span>
            </div>
            <button
              type="button"
              className="btn sm"
              onClick={() =>
                open({
                  level: "source",
                  label: `${item.source.file}, ${placeText(item.source)}`,
                  lines: [{ title: `Trade ${item.trade.trade_id} as the tradebook has it`, source: item.source }],
                })
              }
            >
              Source line
            </button>
          </li>
        ))}
      </ul>
    </>
  );
}

// Dividends: each one, converted at SBI's rate for its specified date.
export function DividendsView({ body, open }: { body: DividendsEvidence; open: Open }) {
  return (
    <>
      <ValueHead label={body.value.label} amount={body.value.amount} rules={body.rules} awaiting={body.awaiting_ca_confirmation} />
      <p className="small muted">
        {plural(body.conversions.length, "dividend")}, each converted at SBI&apos;s TT buying rate for its specified date. Choose one to see
        its line in the statement and its row in the rate file.
      </p>
      <div className="table-wrap">
        <table className="table">
          <thead>
            <tr>
              <th>Paid</th>
              <th>Payer</th>
              <th className="num">Gross</th>
              <th>Rate used</th>
              <th className="num">Rupees</th>
              <th aria-hidden="true" />
            </tr>
          </thead>
          <tbody>
            {body.conversions.map((item, index) => (
              <PickRow key={item.id} label={`${item.dividend.payer}, ${item.dividend.pay_date}`} onOpen={() => open({ level: "record", id: body.next[index], label: `${item.dividend.payer}, ${formatDate(item.dividend.pay_date)}` })}>
                <td className="tiny">{formatDate(item.dividend.pay_date)}</td>
                <td className="small">
                  {item.dividend.payer} <span className="faint tiny">{item.dividend.country}</span>
                </td>
                <td className="num tiny">
                  {item.original.currency} {item.original.amount}
                </td>
                <td className="tiny">
                  {item.rate.value} on {formatDate(item.rate_date)}
                  {item.rate_date !== item.specified_date && <span className="faint"> (none on {formatDate(item.specified_date)}: the last before it)</span>}
                </td>
                <td className="num">
                  <Amount value={item.rupees} />
                </td>
              </PickRow>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

// The source panel for a dividend's conversion or tax: its row and, where the tax is on a row of its own, that row.
function dividendSource(body: ConversionEvidence, title: string) {
  const { source, tax_source } = body.dividend;
  return {
    level: "source" as const,
    label: `${source.file}, ${placeText(source)}${tax_source ? ` and ${placeText(tax_source)}` : ""}`,
    lines: dividendLines(body.dividend, title),
    rate: body.rate,
    note: tax_source ? OWN_ROW : undefined,
  };
}

export function ConversionView({ body, open }: { body: ConversionEvidence; open: Open }) {
  const { conversion } = body;
  return (
    <>
      <ValueHead label={body.value.label} amount={body.value.amount} rules={[body.rule]} awaiting={body.awaiting_ca_confirmation} />
      <div className="formula">
        {conversion.original.currency} {conversion.original.amount} × {body.rate.value} (SBI TT buying rate, {conversion.original.currency},{" "}
        {body.rate.date}) = {conversion.converted.amount}
        <span className="faint"> · rounded to the paisa: {formatInr(body.value.amount)}</span>
      </div>
      <dl className="meta-grid">
        <div>
          <dt>Specified date</dt>
          <dd>{formatDate(conversion.specified_date)}</dd>
        </div>
        <div>
          <dt>Rate date</dt>
          <dd>{formatDate(conversion.rate_date)}</dd>
        </div>
      </dl>
      {conversion.note && <Notice tone="info">{conversion.note}</Notice>}
      <div className="row">
        <button
          type="button"
          className="btn"
          onClick={() => open(dividendSource(body, "The dividend as the statement has it"))}
        >
          {body.dividend.tax_source ? "Source lines and rate row" : "Source line and rate row"}
        </button>
      </div>
    </>
  );
}

// The foreign tax credit: each dividend's tax, converted under the FTC rule and capped at the treaty rate.
export function CreditView({ body, open }: { body: CreditEvidence; open: Open }) {
  const figures = body.figures;
  return (
    <>
      <ValueHead label={body.value.label} amount={body.value.amount} rules={body.rules} awaiting={body.awaiting_ca_confirmation} />
      {body.waiting_for.length > 0 ? (
        <Notice tone="warn">
          {WAITING}: {body.waiting_for.join(", ")}. Everything else below is worked out; give the inputs in the credit panel and run again.
        </Notice>
      ) : (
        <div className="formula">
          lower of creditable foreign tax {figures.creditable_inr} and Indian tax {figures.indian_tax_inr} ({body.indian_tax_rate}% of{" "}
          {figures.income_inr}) = {body.value.amount}
          {isPositive(figures.above_treaty_inr) && (
            <span className="faint"> · {figures.above_treaty_inr} was withheld above the treaty rate and gets no credit</span>
          )}
        </div>
      )}
      <p className="small muted">
        {body.statement.form} under {body.statement.law}, due by {formatDate(body.statement.due)} when the return is filed on time.
        {body.statement.accountant_threshold !== null &&
          ` An accountant verifies it where the year's foreign tax is ${formatInr(body.statement.accountant_threshold)} or more: these dividends alone ${body.statement.accountant_needed_for_these ? "reach" : "do not reach"} it.`}
      </p>
      <div className="table-wrap">
        <table className="table">
          <thead>
            <tr>
              <th>Paid</th>
              <th>Payer</th>
              <th className="num">Withheld</th>
              <th className="num">Treaty</th>
              <th className="num">Creditable</th>
              <th className="num">Tax in rupees</th>
              <th className="num">Creditable in rupees</th>
              <th aria-hidden="true" />
            </tr>
          </thead>
          <tbody>
            {body.lines.map((line, index) => (
              <PickRow key={line.conversion.id} label={`Tax withheld by ${line.dividend.payer}, ${line.pay_date}`} onOpen={() => open({ level: "record", id: body.next[index], label: `Tax withheld by ${line.dividend.payer}, ${formatDate(line.pay_date)}` })}>
                <td className="tiny">{formatDate(line.pay_date)}</td>
                <td className="small">{line.dividend.payer}</td>
                <td className="num tiny">
                  {line.currency} {line.withheld}
                </td>
                <td className="num tiny">{line.treaty_rate === null ? <span className="waiting">Waiting</span> : `${line.treaty_rate}%`}</td>
                <td className="num tiny">{line.creditable === null ? <span className="waiting">Waiting</span> : `${line.currency} ${line.creditable}`}</td>
                <td className="num">
                  <Amount value={line.rupees} />
                </td>
                <td className="num">
                  <Amount value={line.creditable_rupees} />
                </td>
              </PickRow>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

export function TaxView({ body, open }: { body: TaxEvidence; open: Open }) {
  const { conversion, treaty } = body;
  return (
    <>
      <ValueHead label={body.value.label} amount={body.value.amount} rules={[body.rule]} awaiting={body.awaiting_ca_confirmation} />
      <div className="formula">
        {conversion.original.currency} {conversion.original.amount} × {body.rate.value} (SBI TT buying rate, {conversion.original.currency},{" "}
        {body.rate.date}) = {conversion.converted.amount}
        <span className="faint"> · rounded to the paisa: {formatInr(body.value.amount)}</span>
      </div>
      {treaty.treaty_rate === null ? (
        <Notice tone="warn">{WAITING}: the treaty rate for {body.dividend.record.country as string}. Until it is given, the credit for this tax waits.</Notice>
      ) : (
        <div className="formula">
          treaty {treaty.treaty_rate}% of the gross allows {conversion.original.currency} {treaty.allowed}; creditable {conversion.original.currency}{" "}
          {treaty.creditable} = {treaty.creditable_rupees} in rupees
        </div>
      )}
      {body.dividend.tax_source && (
        <p className="small muted">
          Read from {placeText(body.dividend.tax_source)} of {body.dividend.tax_source.file || "the statement"}, a row of its own, paired with the dividend by
          its pay date, ISIN and currency.
        </p>
      )}
      <dl className="meta-grid">
        <div>
          <dt>Specified date</dt>
          <dd>{formatDate(conversion.specified_date)}: the last day of the month before the tax was withheld</dd>
        </div>
        <div>
          <dt>Rate date</dt>
          <dd>{formatDate(conversion.rate_date)}</dd>
        </div>
      </dl>
      {conversion.note && <Notice tone="info">{conversion.note}</Notice>}
      <div className="row">
        <button
          type="button"
          className="btn"
          onClick={() => open(dividendSource(body, "The dividend and its tax as the statement has them"))}
        >
          {body.dividend.tax_source ? "Source lines and rate row" : "Source line and rate row"}
        </button>
      </div>
    </>
  );
}

// A funds ledger figure: its entries, each with the balance printed and the balance its entries give.
export function LedgerView({ body, open }: { body: LedgerEvidence; open: Open }) {
  return (
    <>
      <ValueHead label={body.value.label} amount={body.value.amount} rules={[body.rule]} awaiting={body.awaiting_ca_confirmation} />
      <p className="small muted">
        {body.entries.length ? `${plural(body.entries.length, "entry", "entries")}, oldest first. Choose one to see its balance worked through and its line in the statement.` : "No entry adds to this figure."}
      </p>
      {body.entries.length > 0 && (
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th className="num">No.</th>
                <th>Date</th>
                <th>Kind</th>
                <th className="num">Credit</th>
                <th className="num">Debit</th>
                <th className="num">Balance printed</th>
                <th className="num">Balance its entries give</th>
                <th aria-hidden="true" />
              </tr>
            </thead>
            <tbody>
              {body.entries.map((entry, index) => {
                const breaks = !sameDecimal(entry.balance, entry.expected_balance);
                return (
                  <PickRow key={entry.id} label={`Entry ${entry.sequence}, ${entry.traded}`} onOpen={() => open({ level: "record", id: body.next[index], label: `Entry ${entry.sequence}, ${formatDate(entry.traded)}` })}>
                    <td className="num">{entry.sequence}</td>
                    <td className="tiny">{formatDate(entry.traded)}</td>
                    <td className="tiny">
                      {entry.kind} <span className="faint mono">{entry.code}</span>
                    </td>
                    <td className="num">
                      <Amount value={entry.credit} />
                    </td>
                    <td className="num">
                      <Amount value={entry.debit} />
                    </td>
                    <td className="num">
                      <Amount value={entry.balance} />
                    </td>
                    <td className="num">
                      <Amount value={entry.expected_balance} />
                      {breaks && (
                        <div>
                          <Badge tone="bad">Breaks</Badge>
                        </div>
                      )}
                    </td>
                  </PickRow>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

export function EntryView({ body, open }: { body: LedgerEntryEvidence; open: Open }) {
  const { balance } = body;
  const adds = isZero(balance.difference);
  return (
    <>
      <ValueHead label={`${body.value.label}: balance printed`} amount={body.value.amount} rules={[body.rule]} awaiting={body.awaiting_ca_confirmation} />
      <div className="formula">
        {balance.before} + {balance.credit} − {balance.debit} = {balance.expected}
        <span className="faint"> · the balance before is {balance.before_is}</span>
      </div>
      <dl className="meta-grid">
        <div>
          <dt>Balance its entries give</dt>
          <dd>
            <Amount value={balance.expected} />
          </dd>
        </div>
        <div>
          <dt>Balance printed</dt>
          <dd>
            <Amount value={balance.printed} />
          </dd>
        </div>
        <div>
          <dt>Difference</dt>
          <dd className="row">
            <Amount value={balance.difference} /> {adds ? <Badge tone="good">Adds up</Badge> : <Badge tone="bad">Does not add up (E3)</Badge>}
          </dd>
        </div>
      </dl>
      <div className="row">
        <button
          type="button"
          className="btn"
          onClick={() =>
            open({
              level: "source",
              label: `${body.entry.source.file}, ${placeText(body.entry.source)}`,
              lines: [{ title: "The entry as the statement has it", source: body.entry.source }],
            })
          }
        >
          Source line
        </button>
      </div>
    </>
  );
}

const STATUS_TONE: Record<string, "good" | "bad" | "warn" | "neutral"> = {
  matched: "good",
  "missing from the bank": "bad",
  ambiguous: "warn",
  "not matched": "neutral",
  "credited short": "bad",
  "credited over": "warn",
  "lines disagree": "bad",
  "nothing to pay": "neutral",
  settled: "good",
  "not settled": "warn",
  "paid as approved": "good",
  "paid with differences": "bad",
  "paid more than once": "bad",
  "not paid": "bad",
  "not due yet": "neutral",
  "not approved": "bad",
  rejected: "warn",
  returned: "warn",
  found: "good",
  "not in the files": "bad",
  "not in the AIS": "warn",
  "no bank credit": "warn",
  "not compared": "neutral",
};

// What each side of a pairing is, for the source panel's title and the line that compares their totals.
const SIDE_SOURCE: Record<string, string> = {
  Ledger: "The ledger line as the statement has it",
  Report: "The line as the settlement report has it",
  Approved: "The payment as the approved list has it",
  "Bank report": "The line as the bank's payment report has it",
  AIS: "The sale as the AIS lists it",
  Tradebook: "The trade as the tradebook has it",
  "Form 26AS": "The line as Form 26AS has it",
};
const SIDE_NOUN: Record<string, string> = {
  Ledger: "ledger",
  Report: "settlement",
  Approved: "approved",
  Bank: "bank",
  "Bank report": "bank",
  AIS: "AIS",
  Tradebook: "tradebook",
  "Form 26AS": "Form 26AS",
};

function reconAmount(item: ReconItem): string | null {
  if (item.amount !== undefined) return item.amount;
  if (item.credit && isPositive(item.credit)) return item.credit;
  return item.debit ?? null;
}

// The ledger against the bank: the lines behind a figure, each with its status.
export function ReconView({ body, open }: { body: ReconEvidence; open: Open }) {
  return (
    <>
      <ValueHead label={body.value.label} amount={body.value.amount} rules={[body.rule]} awaiting={body.awaiting_ca_confirmation} />
      <p className="small muted">{body.lines.length ? `${plural(body.lines.length, "line")}. Choose one to see what it pairs with.` : "No line adds to this figure."}</p>
      {body.lines.length > 0 && (
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>Status</th>
                <th>Date</th>
                <th>Line</th>
                <th className="num">Amount</th>
                <th>Where</th>
                <th aria-hidden="true" />
              </tr>
            </thead>
            <tbody>
              {body.lines.map((item, index) => (
                <PickRow key={item.id} label={`${item.status} line`} onOpen={() => open({ level: "record", id: body.next[index], label: item.narration ?? `${item.kind ?? "Line"} on ${formatDate(item.traded ?? item.posted ?? "")}` })}>
                  <td>
                    <Badge tone={STATUS_TONE[item.status] ?? "neutral"}>{item.status}</Badge>
                  </td>
                  <td className="tiny">{formatDate(item.traded ?? item.posted ?? "")}</td>
                  <td className="small">{item.narration ?? item.kind}</td>
                  <td className="num">
                    <Amount value={reconAmount(item)} />
                  </td>
                  <td className="tiny mono">
                    {item.place.file}, {placeText(item.place)}
                  </td>
                </PickRow>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

export function LineView({ body, open }: { body: ReconLineEvidence; open: Open }) {
  const left = body.sides?.left ?? "Ledger";
  const right = body.sides?.right ?? "Bank";
  const all = [...(body.ledger ?? body.report ?? []).map((item) => ({ side: left, item })), ...body.bank.map((item) => ({ side: right, item }))];
  const source = (side: string) => SIDE_SOURCE[side] ?? "The bank line as the statement has it";
  const how = (link: NonNullable<ReconLineEvidence["link"]>) =>
    body.paired_by ? `by ${body.paired_by}` : link.kind === "reference" ? "the same UTR" : link.kind.replace(/_/g, " ");
  return (
    <>
      <ValueHead label={body.value.label} amount={body.value.amount} rules={[body.rule]} awaiting={body.awaiting_ca_confirmation} />
      <div className="row">
        <Badge tone={STATUS_TONE[body.status] ?? "neutral"}>{body.status}</Badge>
        <span className="small">{body.said}</span>
      </div>
      {body.link && (
        <div className="formula">
          {SIDE_NOUN[left] ?? left.toLowerCase()} {body.link.left_total} against {SIDE_NOUN[right] ?? right.toLowerCase()} {body.link.right_total}: difference{" "}
          {body.link.difference} ({how(body.link)})
        </div>
      )}
      <ul className="files" style={{ marginTop: 0 }}>
        {all.map(({ side, item }) => (
          <li key={item.id} style={{ gridTemplateColumns: "minmax(0, 1fr) auto" }}>
            <div className="stack" style={{ gap: 2 }}>
              <span className="row">
                <Badge>{side}</Badge>
                <span className="small">{item.narration ?? item.kind}</span>
                <Amount value={reconAmount(item)} />
              </span>
              <span className="tiny faint">
                {formatDate(item.traded ?? item.posted ?? "")} · {item.place.file}, {placeText(item.place)}
              </span>
            </div>
            <button
              type="button"
              className="btn sm"
              onClick={() =>
                open({
                  level: "source",
                  label: `${item.place.file}, ${placeText(item.place)}`,
                  lines: [{ title: source(side), source: item.place }],
                })
              }
            >
              Source line
            </button>
          </li>
        ))}
      </ul>
    </>
  );
}
