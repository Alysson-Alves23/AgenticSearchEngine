import { PageHeader } from "@/components/page-header";
import { brands } from "@/lib/mock-data";
import { ArrowRight, Building2, ChevronDown, Plus, TrendingDown, TrendingUp } from "lucide-react";
import Link from "next/link";

export default function BrandsPage() {
  return (
    <div className="page-wrap brands-page">
      <PageHeader title="Brands" description="Track the entities that agents mention, recommend, rank, and support with sources.">
        <button className="select-button" type="button">Last 30 days <ChevronDown size={15}/></button>
        <button className="primary-button" type="button"><Plus size={15}/> Track brand</button>
      </PageHeader>

      <section className="brand-card-grid">
        {brands.map((brand, index) => (
          <Link href={`/brands/${brand.slug}`} className="brand-card" key={brand.slug}>
            <div className="brand-card-head"><span className={`brand-avatar ${brand.tone}`}>{brand.initials}</span><span className={`brand-trend ${brand.trend >= 0 ? "up" : "down"}`}>{brand.trend >= 0 ? <TrendingUp size={13}/> : <TrendingDown size={13}/>} {Math.abs(brand.trend)}%</span></div>
            <h2>{brand.name}</h2><p>{index === 0 ? "Primary brand" : "Competitor"}</p>
            <div className="brand-visibility"><span>AI visibility</span><strong>{brand.mentionRate}%</strong><i><b style={{ width: `${brand.mentionRate}%` }}/></i></div>
            <dl><div><dt>Mentions</dt><dd>{brand.mentions.toLocaleString()}</dd></div><div><dt>Recommended</dt><dd>{brand.recommendations}</dd></div><div><dt>Top-1</dt><dd>{brand.topOne}%</dd></div><div><dt>Citations</dt><dd>{brand.citations}</dd></div></dl>
            <span className="brand-card-link">Open brand intelligence <ArrowRight size={14}/></span>
          </Link>
        ))}
        <button className="add-brand-card"><span><Building2 size={24}/></span><strong>Add a brand</strong><small>Track a new entity and its aliases</small></button>
      </section>

      <section className="panel brand-benchmark-panel">
        <header className="panel-head"><div><h2>Competitive visibility benchmark</h2><p>Observed share across 2,840 responses</p></div><Link href="/comparisons">Open comparison <ArrowRight size={14}/></Link></header>
        <div className="benchmark-table">
          <div className="benchmark-head"><span>Brand</span><span>Mention share</span><span>Recommendation share</span><span>Top-1 share</span><span>Citation share</span></div>
          {brands.map((brand) => <div className="benchmark-row" key={brand.slug}><span><i className={`brand-avatar ${brand.tone}`}>{brand.initials}</i><strong>{brand.name}</strong></span><span><b style={{ width: `${brand.mentionRate}%` }}/><em>{brand.mentionRate}%</em></span><span><b style={{ width: `${brand.recommendations / 20}%` }}/><em>{(brand.recommendations / brand.mentions * 100).toFixed(1)}%</em></span><span><b style={{ width: `${brand.topOne}%` }}/><em>{brand.topOne}%</em></span><span><b style={{ width: `${brand.citations / 11}%` }}/><em>{(brand.citations / 2840 * 100).toFixed(1)}%</em></span></div>)}
        </div>
      </section>
    </div>
  );
}
