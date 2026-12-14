const ALLOWED_FILES = new Set([
  'WorldDaily_EN_DailyPhrases80.mp3',
  'WorldDaily_KO_DailyPhrases90.mp3',
  'WorldDaily_ZH_TW_DailyPhrases90.mp3',
  'WorldDaily_ZH_CN_DailyPhrases90.mp3',
  'WorldDaily_ES_MX_DailyPhrases90.mp3',
  'WorldDaily_ES_ES_DailyPhrases90.mp3',
  'WorldDaily_FR_DailyPhrases90.mp3',
  'WorldDaily_IT_DailyPhrases90.mp3',
  'WorldDaily_DE_DailyPhrases90.mp3',
  'WorldDaily_EN_GB_DailyPhrases80.mp3',
  'WorldDaily_ZH_HK_DailyPhrases90.mp3',
  'WorldDaily_PT_BR_DailyPhrases90.mp3',
  'WorldDaily_TH_DailyPhrases90.mp3',
  'WorldDaily_VI_DailyPhrases90.mp3',
  'WorldDaily_ID_DailyPhrases90.mp3',
  'WorldDaily_FIL_DailyPhrases90.mp3',
  'WorldDaily_KM_DailyPhrases90.mp3',
  // Wave 2 (13 languages)
  'WorldDaily_EN_AU_DailyPhrases90.mp3',
  'WorldDaily_EL_DailyPhrases90.mp3',
  'WorldDaily_FI_DailyPhrases90.mp3',
  'WorldDaily_SV_DailyPhrases90.mp3',
  'WorldDaily_NB_DailyPhrases90.mp3',
  'WorldDaily_CS_DailyPhrases90.mp3',
  'WorldDaily_PL_DailyPhrases90.mp3',
  'WorldDaily_TR_DailyPhrases90.mp3',
  'WorldDaily_DA_DailyPhrases90.mp3',
  'WorldDaily_NL_DailyPhrases90.mp3',
  'WorldDaily_MS_DailyPhrases90.mp3',
  'WorldDaily_HU_DailyPhrases90.mp3',
  'WorldDaily_PT_PT_DailyPhrases90.mp3'
]);

const RELEASE_BASE = 'https://github.com/bijinkoku/world-daily-app/releases/download/audio-v2';

export async function onRequest(context) {
  const { request, params, env } = context;

  if (request.method === 'OPTIONS') {
    return new Response(null, {
      status: 204,
      headers: {
        'Access-Control-Allow-Origin': '*',
        'Access-Control-Allow-Methods': 'GET, HEAD, OPTIONS',
        'Access-Control-Allow-Headers': 'Range'
      }
    });
  }

  if (request.method !== 'GET' && request.method !== 'HEAD') {
    return new Response('Method Not Allowed', { status: 405 });
  }

  const file = params.file;
  if (!file || !ALLOWED_FILES.has(file)) {
    return new Response('Not Found', { status: 404 });
  }

  const url = new URL(request.url);
  const isDownload = url.searchParams.get('download') === '1';
  const rangeHeader = request.headers.get('Range');

  // 将来 Cloudflare R2 バインディング (AUDIO_BUCKET) を接続した場合は優先して配信
  if (env && env.AUDIO_BUCKET) {
    const r2Options = rangeHeader ? { range: request.headers } : undefined;
    const obj = await env.AUDIO_BUCKET.get(file, r2Options);
    if (!obj) {
      return new Response('Audio not found in R2', { status: 404 });
    }
    const headers = new Headers();
    obj.writeHttpMetadata(headers);
    headers.set('Content-Type', 'audio/mpeg');
    headers.set('Accept-Ranges', 'bytes');
    headers.set('Access-Control-Allow-Origin', '*');
    headers.set('Cache-Control', 'public, max-age=86400');
    headers.set(
      'Content-Disposition',
      `${isDownload ? 'attachment' : 'inline'}; filename="${file}"`
    );
    if (obj.range && typeof obj.range.offset === 'number' && typeof obj.range.length === 'number') {
      const start = obj.range.offset;
      const end = start + obj.range.length - 1;
      headers.set('Content-Range', `bytes ${start}-${end}/${obj.size}`);
      headers.set('Content-Length', String(obj.range.length));
      return new Response(request.method === 'HEAD' ? null : obj.body, {
        status: 206,
        headers
      });
    }
    headers.set('Content-Length', String(obj.size));
    return new Response(request.method === 'HEAD' ? null : obj.body, {
      status: 200,
      headers
    });
  }

  // GitHub Releases から取得し、Cloudflare エッジキャッシュ＋audio/mpeg正規化して配信
  const upstreamUrl = `${RELEASE_BASE}/${encodeURIComponent(file)}`;
  const upstreamHeaders = new Headers();
  if (rangeHeader) {
    upstreamHeaders.set('Range', rangeHeader);
  }
  upstreamHeaders.set('User-Agent', 'world-daily-app-audio-proxy/1.0');

  const upstream = await fetch(upstreamUrl, {
    method: request.method,
    headers: upstreamHeaders,
    redirect: 'follow',
    cf: {
      cacheTtl: 86400,
      cacheEverything: true
    }
  });

  if (!upstream.ok && upstream.status !== 206) {
    return new Response('Upstream audio fetch failed', { status: upstream.status });
  }

  const resHeaders = new Headers();
  resHeaders.set('Content-Type', 'audio/mpeg');
  resHeaders.set('Accept-Ranges', 'bytes');
  resHeaders.set('Access-Control-Allow-Origin', '*');
  resHeaders.set('Cache-Control', 'public, max-age=86400');
  resHeaders.set(
    'Content-Disposition',
    `${isDownload ? 'attachment' : 'inline'}; filename="${file}"`
  );

  const contentLength = upstream.headers.get('Content-Length');
  if (contentLength) resHeaders.set('Content-Length', contentLength);
  const contentRange = upstream.headers.get('Content-Range');
  if (contentRange) resHeaders.set('Content-Range', contentRange);
  const etag = upstream.headers.get('ETag');
  if (etag) resHeaders.set('ETag', etag);

  return new Response(request.method === 'HEAD' ? null : upstream.body, {
    status: upstream.status,
    headers: resHeaders
  });
}
