/** 后端接口封装：统一 JSON、错误消息与 401 处理。 */

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

let unauthorizedHandler = () => {};

export function onUnauthorized(handler) {
  unauthorizedHandler = handler;
}

function detailFrom(payload, status) {
  if (payload && typeof payload === 'object') {
    if (typeof payload.detail === 'string') return payload.detail;
    if (Array.isArray(payload.detail) && payload.detail.length) {
      const first = payload.detail[0];
      return first.msg || '参数不合法';
    }
  }
  return `请求失败（HTTP ${status}）`;
}

async function request(path, options = {}) {
  const { method = 'GET', body, form, headers = {} } = options;
  const init = {
    method,
    credentials: 'same-origin',
    headers: { Accept: 'application/json', ...headers },
  };
  if (body !== undefined) {
    init.headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(body);
  }
  if (form !== undefined) {
    init.body = form;
  }

  let response;
  try {
    response = await fetch(path, init);
  } catch (error) {
    throw new ApiError('网络错误，请检查服务是否在运行', 0);
  }
  if (response.status === 401) {
    unauthorizedHandler();
    throw new ApiError('登录已过期，请重新登录', 401);
  }
  if (response.status === 204) return null;

  const text = await response.text();
  let payload = null;
  if (text) {
    try {
      payload = JSON.parse(text);
    } catch {
      payload = null;
    }
  }
  if (!response.ok) {
    throw new ApiError(detailFrom(payload, response.status), response.status);
  }
  return payload;
}

export const api = {
  get: (path) => request(path),
  post: (path, body) => request(path, { method: 'POST', body }),
  put: (path, body) => request(path, { method: 'PUT', body }),
  del: (path) => request(path, { method: 'DELETE' }),
  upload: (path, form) => request(path, { method: 'POST', form }),
};

/** 把对象序列化成查询串，跳过空值。 */
export function qs(params) {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value === undefined || value === null || value === '' || value === false) return;
    search.set(key, String(value));
  });
  const text = search.toString();
  return text ? `?${text}` : '';
}

/** 触发浏览器下载（带 Cookie 的 GET 直接跳转即可）。 */
export function download(path) {
  const link = document.createElement('a');
  link.href = path;
  link.rel = 'noopener';
  document.body.append(link);
  link.click();
  link.remove();
}
