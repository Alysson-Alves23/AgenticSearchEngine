import { CircleDot } from "lucide-react";

export function PageHeader({
  title,
  description,
  eyebrow = "AI AGENT VISIBILITY",
  children,
}: {
  title: string;
  description: string;
  eyebrow?: string;
  children?: React.ReactNode;
}) {
  return (
    <section className="page-heading">
      <div>
        <div className="eyebrow"><CircleDot size={13} /> {eyebrow}</div>
        <h1>{title}</h1>
        <p>{description}</p>
      </div>
      {children ? <div className="heading-actions">{children}</div> : null}
    </section>
  );
}
