"use client";

import { brands } from "@/lib/mock-data";
import { ArrowRight, Check, ChevronDown, Plus, X } from "lucide-react";
import Link from "next/link";
import type { CSSProperties } from "react";
import { useState } from "react";

const dimensions = [
  { label: "Mention share", values: [68, 58, 34] },
  { label: "Recommendation share", values: [41, 42, 39] },
  { label: "Top-1 share", values: [48, 40, 22] },
  { label: "Citation share", values: [25, 28, 10] },
  { label: "Positive perception", values: [72, 64, 69] },
];

export function ComparisonsView() {
  const [selected, setSelected] = useState(["hubspot", "salesforce", "pipedrive"]);
  const selectedBrands = selected.map((slug) => brands.find((brand) => brand.slug === slug)!).filter(Boolean);

  function remove(slug: string) { if (selected.length > 2) setSelected((items) => items.filter((item) => item !== slug)); }
  function addBrand() { const candidate = brands.find((brand) => !selected.includes(brand.slug)); if (candidate) setSelected((items) => [...items, candidate.slug]); }

  return (
    <>
      <section className="comparison-picker panel"><div><span>COMPARE</span>{selectedBrands.map((brand) => <button key={brand.slug}><i className={`brand-avatar ${brand.tone}`}>{brand.initials}</i><strong>{brand.name}</strong><X size={13} onClick={() => remove(brand.slug)}/></button>)}{selected.length < brands.length && <button className="add-compare" onClick={addBrand}><Plus size={15}/> Add brand</button>}</div><button className="select-button">Last 30 days <ChevronDown size={15}/></button></section>
      <section className="comparison-hero-grid">
        {selectedBrands.map((brand, index) => <article className={`comparison-brand-card ${index === 0 ? "featured" : ""}`} key={brand.slug}>{index === 0 && <span className="benchmark-label"><Check size={12}/> Highest visibility</span>}<span className={`brand-avatar ${brand.tone}`}>{brand.initials}</span><h2>{brand.name}</h2><strong>{brand.mentionRate}%</strong><small>AI visibility score</small><i className="score-ring" style={{ "--score": `${brand.mentionRate * 3.6}deg` } as CSSProperties}/><dl><div><dt>Mentions</dt><dd>{brand.mentions.toLocaleString()}</dd></div><div><dt>Recommendations</dt><dd>{brand.recommendations}</dd></div></dl><Link href={`/brands/${brand.slug}`}>View brand <ArrowRight size={14}/></Link></article>)}
      </section>
      <section className="panel comparison-matrix"><header className="panel-head"><div><h2>Visibility dimension comparison</h2><p>Share of qualifying responses by semantic signal</p></div><div className="comparison-legend">{selectedBrands.map((brand, index) => <span key={brand.slug}><i className={`series-${index}`}/>{brand.name}</span>)}</div></header><div className="dimension-list">{dimensions.map((dimension) => <article key={dimension.label}><strong>{dimension.label}</strong><div>{selectedBrands.map((brand, index) => <span key={brand.slug} style={{ "--value": `${dimension.values[index]}%` } as CSSProperties}><i className={`series-${index}`} style={{ width: `${dimension.values[index]}%` }}/><em>{dimension.values[index]}%</em></span>)}</div></article>)}</div></section>
      <div className="comparison-bottom-grid"><section className="panel head-to-head"><header className="panel-head"><div><h2>Head-to-head outcomes</h2><p>Responses where brands appear together</p></div></header><div className="versus-display"><div><span className="brand-avatar orange">HS</span><strong>HubSpot</strong><em>62%</em></div><span>vs.</span><div><span className="brand-avatar blue">SF</span><strong>Salesforce</strong><em>38%</em></div></div><div className="win-distribution"><i/><b/></div><p>HubSpot is ranked ahead in <strong>301 of 486</strong> co-mentioned responses.</p></section><section className="panel perception-contrast"><header className="panel-head"><div><h2>Perception contrast</h2><p>Most distinctive observed statements</p></div></header><div><article><span className="brand-avatar orange">HS</span><div><strong>HubSpot</strong><p><span className="sentiment positive">+</span> “Easy to adopt”</p><p><span className="sentiment positive">+</span> “Strong all-in-one platform”</p><p><span className="sentiment negative">−</span> “Expensive at scale”</p></div></article><article><span className="brand-avatar blue">SF</span><div><strong>Salesforce</strong><p><span className="sentiment positive">+</span> “Deeply customizable”</p><p><span className="sentiment positive">+</span> “Enterprise-grade ecosystem”</p><p><span className="sentiment negative">−</span> “Complex implementation”</p></div></article></div></section></div>
    </>
  );
}
