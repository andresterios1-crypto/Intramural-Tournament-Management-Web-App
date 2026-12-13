export async function onRequest({ env, request }) {
  if (!env.API) {
    return Response.json({ error: 'API unavailable in this environment' }, { status: 503 });
  }

  const upstream = await env.API.fetch(request);
  const response = new Response(upstream.body, upstream);
  response.headers.set('Cache-Control', 'no-store');
  return response;
}
