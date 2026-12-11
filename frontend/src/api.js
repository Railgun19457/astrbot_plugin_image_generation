import { getBridge } from "./bridge";

async function request(method, endpoint, payload) {
  const bridge = getBridge();
  // Vue reactive proxies cannot be structured-cloned by postMessage, so every
  // payload is reduced to plain JSON data before crossing the bridge.
  const plainPayload = JSON.parse(JSON.stringify(payload));
  const send = async (target) => {
    const result = await target[method](endpoint, plainPayload);
    if (result?.status === "error") {
      throw new Error(result.message || "Request failed");
    }
    return result;
  };
  try {
    return await send(bridge);
  } catch (error) {
    // A dev fallback may have been captured before the SDK finished injecting.
    const upgraded = getBridge();
    if (upgraded === bridge) {
      throw error;
    }
    return send(upgraded);
  }
}

export const apiGet = (endpoint, params = {}) => request("apiGet", endpoint, params);
export const apiPost = (endpoint, body = {}) => request("apiPost", endpoint, body);

export async function uploadFile(endpoint, file) {
  const bridge = getBridge();
  const result = await bridge.upload(endpoint, file);
  if (result?.status === "error") {
    throw new Error(result.message || "Upload failed");
  }
  return result;
}

export async function downloadFile(endpoint, filename) {
  const bridge = getBridge();
  await bridge.download(endpoint, {}, filename);
}

export const taskImagePath = (taskId, index, kind = "preview") =>
  `page/tasks/${encodeURIComponent(taskId)}/images/${index}/${kind}`;
