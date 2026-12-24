// How each case the firm starts is filed: under the firm's reference, then the client's reference and the tax
// year the case is given. The firm's part shows what the CA is typing, as they type it.
export default function FilingLabel({ firm }: { firm: string }) {
  const given = firm.trim();
  return (
    <figure className="filing">
      <figcaption className="filing-tab">Each case is filed as</figcaption>
      <p className="filing-label">
        <span className={given ? "filing-part given" : "filing-part"}>{given || "firm reference"}</span>
        <span className="filing-sep" aria-hidden="true">
          /
        </span>
        <span className="filing-part">client reference</span>
        <span className="filing-sep" aria-hidden="true">
          /
        </span>
        <span className="filing-part">tax year</span>
      </p>
    </figure>
  );
}
