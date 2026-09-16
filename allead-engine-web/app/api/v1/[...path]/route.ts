import { NextRequest } from "next/server";
export const dynamic = "force-dynamic";
async function proxy(request: NextRequest, context: {params: Promise<{path:string[]}>}) {
  const {path} = await context.params;
  if (!["auth","workspaces"].includes(path[0])) return new Response(null,{status:404});
  const base = process.env.JAVA_API_URL || "http://127.0.0.1:8085";
  const url = new URL(`/api/v1/${path.map(encodeURIComponent).join("/")}`, base);
  url.search = request.nextUrl.search;
  const headers = new Headers();
  for (const name of ["cookie","content-type","x-xsrf-token","x-csrf-token","idempotency-key","x-request-id"]) {
    const value = request.headers.get(name); if(value) headers.set(name,value);
  }
  try {
    const body = request.method === "GET" ? undefined : await request.text();
    if (body && body.length > 2_000_000) return Response.json({detail:"Requisição muito grande."},{status:413});
    const upstream = await fetch(url,{method:request.method,headers,body,redirect:"manual",cache:"no-store",signal:AbortSignal.timeout(60000)});
    const outgoing = new Headers();
    for(const name of ["content-type","x-request-id","retry-after"]) { const value=upstream.headers.get(name); if(value)outgoing.set(name,value); }
    for(const cookie of upstream.headers.getSetCookie()) outgoing.append("set-cookie",cookie);
    outgoing.set("cache-control","no-store");
    return new Response(upstream.body,{status:upstream.status,headers:outgoing});
  } catch { return Response.json({detail:"A API do produto está indisponível. Tente novamente."},{status:503}); }
}
export const GET=proxy; export const POST=proxy; export const PUT=proxy; export const PATCH=proxy; export const DELETE=proxy;
