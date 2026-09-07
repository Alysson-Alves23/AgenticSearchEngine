import { BrandDetail } from "@/components/brand-detail";
import { brands } from "@/lib/mock-data";

export const dynamicParams = false;

export function generateStaticParams() {
  return brands.map((brand) => ({ slug: brand.slug }));
}

export default async function BrandDetailPage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  return <BrandDetail slug={slug}/>;
}
