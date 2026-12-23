import React from 'react';
import './TalentDensityCard.css';

const percent = value => value == null ? 'Unavailable' : `${Number(value).toFixed(1)}%`;
export default function TalentDensityCard({ data }) {
  if (!data) return null;
  const components = data.components || {};
  const parts = [
    ['Stars & Core Contributors', 50, components.primary_stars_core_pct, 'Share of available released reviews in these placements'],
    ['Section B · 360° values', 30, components.secondary_values_avg_pct, 'Available released 360 scores, converted to a percentage'],
    ['Company Alignment Survey', 20, components.alignment_survey_pct ?? components.tertiary_alignment_pct, 'Company Alignment score out of 100'],
  ];
  return <section className="talent-density-card" data-testid="talent-density-card" aria-label="Talent density policy breakdown">
    <header><div><p className="talent-density-eyebrow">Company dashboard</p><h2>Talent density</h2>{data.cycle_label&&<p>{data.cycle_label}</p>}<p>Current policy · 50% placement + 30% values + 20% Alignment</p></div><div className="talent-density-total"><strong>{data.score_pct==null&&data.coverage?`${data.coverage.released} / ${data.coverage.eligible}`:percent(data.score_pct)}</strong><span>{data.score_pct==null&&data.coverage?'Released review coverage':`Target ${data.target_pct??85}%`}</span></div></header>
    {data.coverage&&!data.coverage.complete&&<p role="status">Available components are shown below. The final company score needs complete coverage.</p>}<div className="talent-density-parts">{parts.map(([title, weight, value, description], i) => <section key={title}><div className="talent-density-part-heading"><span>Part {i + 1}</span><strong>{weight}% weight</strong></div><h3>{title}</h3><div className="talent-density-part-value">{percent(value)}</div><p>{description}</p>{i===2&&data.alignment&&<><p>{data.alignment.response_count} responses{data.alignment.provisional ? ' - Provisional (collection open)' : ' - Collection closed'}</p>{Object.entries(data.alignment.pillars||{}).filter(([,n])=>n!=null).map(([label,n])=><p key={label}>{label}: <strong>{percent(n)}</strong></p>)}</>}<p className="talent-density-contribution">Weighted contribution: {value == null ? 'Unavailable' : `${(value * weight / 100).toFixed(2)} points`}</p></section>)}</div>
    {!!data.missing_reasons?.length&&<section aria-label="Talent density missing data"><h3>What is missing</h3><ul>{data.missing_reasons.map(reason=><li key={reason}>{reason}</li>)}</ul>{!!data.missing?.length&&<details><summary>View employees without a current released result</summary>{data.missing.map((row,i)=><p key={i}>{row.employee_name} - {row.reason}</p>)}</details>}</section>}
    <footer>Section B conversion: (3 − average Section B score) ÷ 2 × 100. A score of 1 maps to 100%; 3 maps to 0%.{data.score_pct == null && ' The company total remains unavailable until all required data is complete.'}</footer>
  </section>;
}
