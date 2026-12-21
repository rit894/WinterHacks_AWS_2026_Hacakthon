import { steps, useStep, move, sampleBoard } from "./walkthrough";

export function Guide() {
  const step = useStep();
  const [title, detail, action] = steps[step];
  const row = sampleBoard(step).inventory[0];
  return <section className="wr-panel guide" aria-label="Interactive walkthrough">
    <div aria-live="polite" aria-atomic="true">
      <div className="wr-eyebrow">Browser simulation | Step {step+1} of {steps.length}</div>
      <h2>{title}</h2><p>{detail}</p>
      <p className="mono">Available {row.available} | Reserved {row.reserved} | In transit {row.inTransit} | Delivered {row.delivered}</p>
    </div>
    <progress aria-label="Walkthrough progress" max={steps.length} value={step+1} />
    <div className="guide-actions">
      {action && <button className="wr-btn wr-btn-primary" onClick={() => move(step+1)}>{action}</button>}
      {step > 0 && <button className="wr-btn wr-btn-secondary" onClick={() => move(step-1)}>Back</button>}
      <button className="wr-btn wr-btn-secondary" onClick={() => move(0)}>Reset demo</button>
    </div>
    <small>Fictional data in this tab. Totals above cover all shelters. Switch roles to explore each view below. Real transactions require the local app.</small>
  </section>;
}