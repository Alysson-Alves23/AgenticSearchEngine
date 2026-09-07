"use client";

import { brands } from "@/lib/mock-data";
import { ArrowLeft, ArrowRight, ChevronDown, ExternalLink, Link2, Medal, MessageSquareQuote, Sparkles, TrendingUp } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

export function BrandDetail({ slug }: { slug: string }) {
  const brand = brands.find((candidate) => candidate.slug === slug) ?? brands[0];
  const [range, setRange] = useState("30 days");
  return (
    <div className="page-wrap brand-detail-page">
      <div className="brand-detail-hero">
        <div className="brand-title-row"><Link href="/brands" className="back-button"><ArrowLeft size={18}/></Link><span className={`brand-avatar ${brand.tone}`}>{brand.initials}</span><div><span className="eyebrow">BRAND INTELLIGENCE</span><h1>{brand.name}</h1><p>Tracked across 14 query groups and 3 AI providers</p></div></div>
        <div className="heading-actions"><button className="select-button" onClick={() => setRange(range === "30 days" ? "90 days" : "30 days")}>Last {range} <ChevronDown size={15}/></button><Link href="/comparisons" className="primary-button">Compare brand <ArrowRight size={15}/></Link></div>
      </div>

      <section className="brand-kpi-grid">
        <article><span><MessageSquareQuote size={17}/></span><div><small>Mention share</small><strong>{brand.mentionRate}%</strong><em><TrendingUp size={12}/> +{Math.abs(brand.trend)}%</em></div></article>
        <article><span><Sparkles size={17}/></span><div><small>Recommendation share</small><strong>{(brand.recommendations / brand.mentions * 100).toFixed(1)}%</strong><em><TrendingUp size={12}/> +8.2%</em></div></article>
        <article><span><Medal size={17}/></span><div><small>Top-1 share</small><strong>{brand.topOne}%</strong><em><TrendingUp size={12}/> +4.1%</em></div></article>
        <article><span><Link2 size={17}/></span><div><small>Citation share</small><strong>{(brand.citations / 2840 * 100).toFixed(1)}%</strong><em><TrendingUp size={12}/> +2.8%</em></div></article>
      </section>

      <div className="brand-main-grid">
        <section className="panel brand-timeline-panel">
          <header className="panel-head"><div><h2>Visibility trajectory</h2><p>Mention, recommendation, and Top-1 share</p></div><div className="chart-legend"><span><i className="teal"/> Mention</span><span><i className="navy"/> Recommendation</span><span><i className="amber"/> Top-1</span></div></header>
          <div className="brand-chart"><svg viewBox="0 0 760 260" preserveAspectRatio="none"><g className="chart-grid-lines"><path d="M0 15H760"/><path d="M0 72H760"/><path d="M0 130H760"/><path d="M0 188H760"/><path d="M0 245H760"/></g><path className="brand-line mention" d="M0 165 C70 158 90 141 145 145 S240 133 290 119 S380 108 435 94 S530 87 580 76 S686 64 760 45"/><path className="brand-line recommend" d="M0 207 C65 197 99 205 145 189 S236 186 290 168 S382 161 435 150 S530 139 580 132 S675 124 760 106"/><path className="brand-line top" d="M0 228 C72 222 95 216 145 220 S238 207 290 202 S381 192 435 183 S527 180 580 170 S680 164 760 151"/></svg><div className="brand-chart-labels"><span>Aug 10</span><span>Aug 17</span><span>Aug 24</span><span>Aug 31</span><span>Sep 07</span></div></div>
        </section>
        <section className="panel perception-summary-panel">
          <header className="panel-head"><div><h2>What agents say</h2><p>Most observed literal perceptions</p></div><Link href="/evidence">All evidence <ArrowRight size={14}/></Link></header>
          <div className="perception-summary-list">
            <div><span className="sentiment positive">+</span><p><strong>“Easy to set up and use”</strong><small>42 observations · 3 providers</small></p><em>32%</em></div>
            <div><span className="sentiment positive">+</span><p><strong>“Strong all-in-one platform”</strong><small>31 observations · 3 providers</small></p><em>24%</em></div>
            <div><span className="sentiment positive">+</span><p><strong>“Excellent native integrations”</strong><small>24 observations · 2 providers</small></p><em>18%</em></div>
            <div><span className="sentiment negative">−</span><p><strong>“Gets expensive as teams scale”</strong><small>19 observations · 3 providers</small></p><em>15%</em></div>
          </div>
        </section>
      </div>

      <div className="brand-secondary-grid">
        <section className="panel competitor-panel"><header className="panel-head"><div><h2>Frequently compared with</h2><p>Entities co-mentioned in the same response</p></div></header><div className="competitor-list">{brands.filter((item) => item.slug !== brand.slug).map((item, index) => <div key={item.slug}><span className={`brand-avatar ${item.tone}`}>{item.initials}</span><div><strong>{item.name}</strong><small>{[486, 291, 208][index]} co-mentions</small></div><span className="win-bar"><i style={{ width: `${[62, 71, 75][index]}%` }}/></span><em>{[62, 71, 75][index]}% win rate</em></div>)}</div></section>
        <section className="panel brand-responses-panel"><header className="panel-head"><div><h2>Representative responses</h2><p>Recent evidence where {brand.name} appears</p></div><Link href="/runs">All runs <ArrowRight size={14}/></Link></header><div>{[
          ["What is the best CRM for a 50-person SaaS team?", "Primary recommendation · Ranked #1", "run_c82e9a"],
          ["Which CRM has the easiest onboarding experience?", "Primary recommendation · Positive perception", "run_48b771"],
          ["Is HubSpot still worth the price for mid-market companies?", "Alternative · Mixed perception", "run_a31d99"],
        ].map(([query, result, id]) => <Link href={`/runs/${id}`} key={id}><span className="provider-pill gemini"><i/> AI response</span><strong>{query}</strong><small>{result}</small><ExternalLink size={14}/></Link>)}</div></section>
      </div>
    </div>
  );
}
