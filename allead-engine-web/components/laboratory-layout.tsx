"use client";

import Image from "next/image";
import { ArrowLeft, ArrowRight, Check, ChevronRight, FlaskConical, FolderOpen, Menu, Plus, X } from "lucide-react";
import type { FormEvent, ReactNode } from "react";

export const preparation = [
  { name: "Marcas", copy: "Defina a marca principal e os concorrentes que este estudo acompanha." },
  { name: "Perguntas", copy: "Escolha o que perguntar aos agentes para investigar este contexto." },
  { name: "Modelos", copy: "Selecione os agentes e modelos que participarão das avaliações." },
  { name: "Protocolos", copy: "Defina instruções e condições para tornar as avaliações consistentes." },
];

export const resultLabels: Record<string, string> = {
  Overview: "Visão dos resultados", Brands: "Desempenho das marcas", Runs: "Respostas",
  Evidence: "Evidências", Sources: "Fontes", Comparações: "Comparações",
};

type Laboratory = { id: string; name: string; organizationId: string; state: string };
type Membership = { organizationId: string; organizationName: string };

export function LaboratoryShell({ memberships, organizationId, laboratory, laboratories, active, busy, mobileOpen, setMobileOpen, onWorkspace, onLaboratory, onDirectory, onNavigate, profile, children }: {
  memberships: Membership[]; organizationId: string; laboratory?: Laboratory; laboratories: Laboratory[];
  active: string; busy: boolean; mobileOpen: boolean; setMobileOpen: (open: boolean) => void;
  onWorkspace: (id: string) => void; onLaboratory: (id: string) => void; onDirectory: () => void;
  onNavigate: (section: string) => void; profile: { displayName: string; email: string }; children: ReactNode;
}) {
  const workspaceName = memberships.find((m) => m.organizationId === organizationId)?.organizationName || "Workspace";
  function nav(label: string, key = label) {
    return <button type="button" key={key} aria-current={active === key ? "page" : undefined} className={active === key ? "active" : ""} onClick={() => onNavigate(key)}><span>{label}</span></button>;
  }
  return <div className="app-shell production-shell laboratory-shell">
    <aside className={`sidebar ${mobileOpen ? "is-open" : ""}`}>
      <div className="brand-lockup"><Image src="/allead-mark.svg" alt="Allead" width={38} height={38} /><div><strong>ALLEAD</strong><span>ENGINE</span></div><button className="lab-close-menu" aria-label="Fechar navegação" onClick={() => setMobileOpen(false)}><X size={18} /></button></div>
      <label className="workspace-switcher"><span className="workspace-avatar"><FolderOpen size={18} /></span><div><small>WORKSPACE</small><select aria-label="Selecionar workspace" value={organizationId} disabled={busy} onChange={(e) => onWorkspace(e.target.value)}>{memberships.map((m) => <option key={m.organizationId} value={m.organizationId}>{m.organizationName}</option>)}</select></div></label>
      <nav className="primary-nav production-nav" aria-label="Workspace"><button type="button" disabled={busy} className={!laboratory ? "active" : ""} aria-current={!laboratory ? "page" : undefined} onClick={onDirectory}><FlaskConical size={17} /><span>Laboratórios</span><em>{laboratories.length}</em></button></nav>
      {laboratory && <><label className="lab-switcher"><small>LABORATÓRIO ABERTO</small><select aria-label="Selecionar laboratório" value={laboratory.id} disabled={busy} onChange={(e) => onLaboratory(e.target.value)}>{laboratories.map((lab) => <option key={lab.id} value={lab.id}>{lab.name}</option>)}</select></label>
        <nav className="primary-nav production-nav lab-nav" aria-label="Laboratório">
          {nav("Visão do laboratório", "Laboratório")}
          <span className="nav-label">PREPARAR ESTUDO</span>
          {preparation.map((item) => nav(item.name))}
          <span className="nav-label">ACOMPANHAR</span>
          {nav("Execuções")}
          <span className="nav-label">ANALISAR RESULTADOS</span>
          {Object.entries(resultLabels).map(([key, label]) => nav(label, key))}
        </nav></>}
      <div className="sidebar-bottom"><div className="profile-row"><span className="profile-avatar">{profile.displayName.slice(0, 2).toUpperCase()}</span><div><strong>{profile.displayName}</strong><small>{profile.email}</small></div></div></div>
    </aside>
    {mobileOpen && <button type="button" className="nav-scrim is-open" aria-label="Fechar menu" onClick={() => setMobileOpen(false)} />}
    <div className="main-shell"><header className="topbar"><button className="mobile-menu" type="button" aria-label="Abrir navegação" onClick={() => setMobileOpen(true)}><Menu size={18} /></button><nav className="lab-breadcrumb" aria-label="Localização"><span title={workspaceName}>{workspaceName}</span><ChevronRight size={14} /><button disabled={busy} onClick={onDirectory}>Laboratórios</button>{laboratory && <><ChevronRight size={14} /><button disabled={busy} onClick={() => onNavigate("Laboratório")}>{laboratory.name}</button></>}</nav><span className="lab-context-label">{laboratory ? "CONTEXTO DO ESTUDO" : "AMBIENTE DE TRABALHO"}</span></header>{children}</div>
  </div>;
}

export function LaboratoryDirectory({ workspaceName, laboratories, creating, busy, onCreate, onCancel, onSubmit, onOpen }: {
  workspaceName: string; laboratories: Laboratory[]; creating: boolean; busy: boolean;
  onCreate: () => void; onCancel: () => void; onSubmit: (event: FormEvent<HTMLFormElement>) => void; onOpen: (id: string) => void;
}) {
  if (creating) return <div className="lab-create panel"><button type="button" className="text-button" disabled={busy} onClick={onCancel}><ArrowLeft size={16} />Voltar aos laboratórios</button><div className="lab-symbol"><FlaskConical size={26} /></div><p className="eyebrow">NOVO ESTUDO · {workspaceName}</p><h1>Criar laboratório</h1><p>Dê um nome ao contexto que deseja investigar. Depois, prepare as marcas, perguntas, modelos e protocolos deste laboratório.</p><form className="production-form" onSubmit={onSubmit}><label className="production-field"><span>Nome do laboratório</span><input autoFocus name="name" required maxLength={200} placeholder="Ex.: Presença da marca no mercado brasileiro" /></label><p className="lab-form-note">Será criado no Workspace <strong>{workspaceName}</strong>.</p><div className="builder-actions"><button type="button" className="text-button" disabled={busy} onClick={onCancel}>Cancelar</button><button type="submit" className="primary-button" disabled={busy}>{busy ? "Criando…" : "Criar laboratório"}<ArrowRight size={16} /></button></div></form></div>;
  return <><div className="page-heading"><div><p className="eyebrow">WORKSPACE · {workspaceName}</p><h1>Laboratórios</h1><p>Um contexto para cada pesquisa, monitoramento ou avaliação.</p></div><button type="button" className="primary-button" disabled={busy} onClick={onCreate}><Plus size={16} />Novo laboratório</button></div>
    <div className="lab-directory-intro"><FlaskConical size={22} /><p>Seu Workspace reúne os laboratórios da equipe. Abra um laboratório para consultar o estudo, preparar suas configurações e explorar as evidências.</p></div>
    {laboratories.length ? <div className="laboratory-grid">{laboratories.map((lab) => <article key={lab.id} className="panel laboratory-card"><div className="lab-card-top"><span className="lab-symbol"><FlaskConical size={22} /></span><span className="lab-card-type">LABORATÓRIO</span></div><h2>{lab.name}</h2><p>Marcas, perguntas, protocolos e execuções reunidos neste contexto.</p><button type="button" className="text-button" disabled={busy} onClick={() => onOpen(lab.id)}>Abrir laboratório<ArrowRight size={17} /></button></article>)}</div> : <section className="panel lab-empty"><FlaskConical size={36} /><h2>Qual será seu primeiro estudo?</h2><p>Crie um laboratório para investigar como os agentes apresentam e recomendam marcas.</p><button type="button" className="primary-button" disabled={busy} onClick={onCreate}><Plus size={16} />Criar primeiro laboratório</button></section>}
  </>;
}

export function LaboratoryHome({ counts, executions, onConfigure, onExecute }: { counts: number[]; executions: number; onConfigure: (index: number) => void; onExecute: () => void }) {
  const complete = counts.filter((count) => count > 0).length;
  return <div className="production-stack"><section className="panel lab-study-intro"><div><p className="eyebrow">PREPARAÇÃO DO ESTUDO</p><h2>{complete === 4 ? "Seu laboratório está preparado" : "Dê forma à sua investigação"}</h2><p>Defina quem observar, o que perguntar e como avaliar. As configurações abaixo são utilizadas nas execuções deste laboratório.</p></div><div className="lab-progress"><strong>{complete}<span> / 4</span></strong><span>etapas preparadas</span><progress aria-label="Preparação do laboratório" max={4} value={complete} /></div></section>
    <div className="lab-preparation-grid">{preparation.map((item, index) => <button type="button" className="panel lab-preparation-card" key={item.name} onClick={() => onConfigure(index)}><span className={`lab-step ${counts[index] ? "complete" : ""}`}>{counts[index] ? <Check size={17} /> : `0${index + 1}`}</span><div><h2>{item.name}</h2><p>{item.copy}</p><span className="lab-step-state">{counts[index] ? `${counts[index]} ${counts[index] === 1 ? ["marca", "pergunta", "modelo", "protocolo"][index] : ["marcas", "perguntas", "modelos", "protocolos"][index]} neste laboratório` : "Configurar esta etapa"}</span></div><ArrowRight size={18} /></button>)}</div>
    <section className="panel lab-execution-entry"><div><p className="eyebrow">ACOMPANHAMENTO</p><h2>Da pergunta à evidência</h2><p>{executions ? `${executions} execuções neste laboratório. Acompanhe o progresso ou explore os resultados de cada avaliação.` : "Quando estiver pronto, escolha as perguntas, os modelos e os protocolos para sua primeira execução."}</p></div><button type="button" className="secondary-button" onClick={onExecute}>Ver execuções<ArrowRight size={16} /></button></section>
  </div>;
}
