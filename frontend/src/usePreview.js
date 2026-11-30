import { reactive } from "vue";
import { apiGet, taskImagePath } from "./api";

const MAX_CONCURRENT_PREVIEWS = 4;

const cache = reactive({});
const inFlight = new Map();
const pendingQueue = [];
let activeCount = 0;

export function previewKey(taskId, index) {
  return `${taskId}:${index}`;
}

function pumpQueue() {
  while (activeCount < MAX_CONCURRENT_PREVIEWS && pendingQueue.length > 0) {
    const job = pendingQueue.shift();
    if (!job || job.cancelled) {
      continue;
    }
    activeCount += 1;
    apiGet(taskImagePath(job.taskId, job.index, "preview"))
      .then((result) => {
        cache[job.key] = { data_url: result?.data_url || "" };
      })
      .catch((error) => {
        cache[job.key] = { error: error?.message || "preview failed" };
      })
      .finally(() => {
        activeCount -= 1;
        inFlight.delete(job.key);
        job.resolve(cache[job.key]);
        pumpQueue();
      });
  }
}

export function usePreview() {
  /**
   * Load one generated image preview through the bridge with deduplication
   * and bounded concurrency.
   *
   * @param {string} taskId Generation task id.
   * @param {number} index 1-based image index.
   * @param {{ priority?: boolean, force?: boolean }} [options] Queue options.
   * @returns {Promise<{data_url?: string, error?: string, loading?: boolean}>}
   */
  function loadPreview(taskId, index, { priority = false, force = false } = {}) {
    const key = previewKey(taskId, index);
    if (!force && cache[key]?.data_url) {
      return Promise.resolve(cache[key]);
    }
    if (!force && cache[key]?.error) {
      return Promise.resolve(cache[key]);
    }
    if (inFlight.has(key)) {
      if (priority) {
        const queuedIndex = pendingQueue.findIndex((job) => job.key === key);
        if (queuedIndex > 0) {
          const [job] = pendingQueue.splice(queuedIndex, 1);
          pendingQueue.unshift(job);
        }
      }
      return inFlight.get(key);
    }

    cache[key] = { loading: true };
    const promise = new Promise((resolve) => {
      const job = { key, taskId, index, resolve, cancelled: false };
      if (priority) {
        pendingQueue.unshift(job);
      } else {
        pendingQueue.push(job);
      }
    });
    inFlight.set(key, promise);
    pumpQueue();
    return promise;
  }

  /**
   * Cancel a queued preview request that has not started yet.
   *
   * @param {string} taskId Generation task id.
   * @param {number} index 1-based image index.
   */
  function cancelPendingPreview(taskId, index) {
    const key = previewKey(taskId, index);
    const queuedIndex = pendingQueue.findIndex((job) => job.key === key);
    if (queuedIndex < 0) {
      return;
    }
    const [job] = pendingQueue.splice(queuedIndex, 1);
    job.cancelled = true;
    inFlight.delete(key);
    if (cache[key]?.loading) {
      delete cache[key];
    }
    job.resolve(null);
  }

  return { cache, loadPreview, cancelPendingPreview };
}
