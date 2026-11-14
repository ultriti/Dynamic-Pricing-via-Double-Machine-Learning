import axios from "axios";

const api = axios.create({
  baseURL: import.meta.env.VITE_API_URL || "http://127.0.0.1:8000",
  timeout: 180000,
});

export const optimizeCustomerAllocation = async (configuration) =>
(await api.post("/api/v1/allocation/optimize", configuration)).data;

export const fetchAllocationResult = async (allocationId, options = {}) =>
(
  await api.get(`/api/v1/allocation/${encodeURIComponent(allocationId)}`, {
    params: options,
  })
).data;

export const downloadAllocationCsv = async (allocationId) =>
(
  await api.get(
    `/api/v1/allocation/${encodeURIComponent(allocationId)}/export`,
    { responseType: "blob" },
  )
).data;

const ACTIVE_DATASET_KEY = "econocausal:activeDatasetId";

export const getActiveDatasetId = () =>
  window.localStorage.getItem(ACTIVE_DATASET_KEY);

export const setActiveDatasetId = (datasetId) => {
  if (datasetId) {
    window.localStorage.setItem(ACTIVE_DATASET_KEY, datasetId);
  } else {
    window.localStorage.removeItem(ACTIVE_DATASET_KEY);
  }
  window.dispatchEvent(new Event("econocausal:activeDatasetChanged"));
};

api.interceptors.request.use((config) => {
  const datasetScoped =
    (config.method === "get" &&
      ((config.url?.startsWith("/api/v1/dataset/") &&
        config.url !== "/api/v1/dataset/list") ||
        config.url === "/api/v1/causal/identify" ||
        config.url === "/api/v1/model/ite" ||
        config.url === "/api/v1/model/uplift-data")) ||
    (config.method === "post" && config.url === "/api/v1/causal/train");
  const datasetId = window.localStorage.getItem(ACTIVE_DATASET_KEY);

  if (datasetScoped && datasetId) {
    config.params = { ...config.params, dataset_id: datasetId };
  }
  return config;
});

export const getApiErrorMessage = (error) => {
  const detail = error.response?.data?.detail;
  if (typeof detail === "string") return detail;
  if (detail?.message) {
    const missing = (
      detail.missing_columns ??
      detail.missing_features ??
      detail.missing
    )?.join(", ");
    return missing ? `${detail.message} Missing: ${missing}.` : detail.message;
  }
  const missing = detail?.missing_columns ?? detail?.missing_features;
  if (missing?.length) return `Missing required columns: ${missing.join(", ")}.`;
  return error.message || "The request could not be completed.";
};

export const checkApiHealth = async () => (await api.get("/api/v1/health")).data;

export const uploadDataset = async (file) => {
  const formData = new FormData();
  formData.append("file", file);
  const { data } = await api.post("/api/v1/dataset/upload", formData);
  setActiveDatasetId(data.dataset_id);
  return data;
};

export const fetchDatasetList = async () =>
  (await api.get("/api/v1/dataset/list")).data;

export const fetchCausalDag = async () =>
  (await api.get("/api/v1/causal/dag")).data;

export const identifyCausalEffect = async (datasetId) =>
  (await api.get("/api/v1/causal/identify", { params: { dataset_id: datasetId } }))
    .data;

export const trainCausalModel = async (datasetId) =>
  (await api.post("/api/v1/causal/train", null, {
    params: { dataset_id: datasetId },
  })).data;

export const fetchDatasetDetails = async (datasetId) =>
  (
    await api.get("/api/v1/dataset/inspect", {
      params: { dataset_id: datasetId },
    })
  ).data;

export const fetchDatasetPreview = async () =>
  (await api.get("/api/v1/dataset/preview")).data;

export const fetchDatasetSummary = async () =>
  (await api.get("/api/v1/dataset/summary")).data;

export const fetchColumnStatistics = async () =>
  (await api.get("/api/v1/dataset/columns")).data;

export const fetchValueCounts = async (column) =>
  (await api.get(`/api/v1/dataset/value-counts/${encodeURIComponent(column)}`)).data;

export const fetchColumnDistribution = async (column) =>
  (
    await api.get(
      `/api/v1/dataset/distribution/${encodeURIComponent(column)}`,
    )
  ).data;

export const fetchCorrelationMatrix = async () =>
  (await api.get("/api/v1/dataset/correlation")).data;

export const fetchScatterPlot = async (x, y, sample = 500) =>
  (
    await api.get("/api/v1/dataset/scatter", {
      params: { x, y, sample },
    })
  ).data;

export const fetchModelStatus = async () =>
  (await api.get("/api/v1/model/status")).data;

export const fetchModelList = async () =>
  (await api.get("/api/v1/model/list")).data;

export const fetchModelInfo = async () =>
  (await api.get("/api/v1/model/info")).data;

export const fetchModelPredictions = async () =>
  (await api.get("/api/v1/model/ite")).data;

export const fetchUpliftData = async () =>
  (await api.get("/api/v1/model/uplift-data")).data;

export const trainArchiveCampaignModel = async () =>
  (await api.post("/api/v1/archive-campaign/train")).data;

export const fetchArchiveCampaignReport = async () =>
  (await api.get("/api/v1/archive-campaign/report")).data;

export const fetchArchiveCampaignScores = async ({
  offset = 0,
  limit = 50,
  minimumEffect,
  query,
} = {}) =>
  (
    await api.get("/api/v1/archive-campaign/scores", {
      params: { offset, limit, minimum_effect: minimumEffect, query },
    })
  ).data;

export const fetchPropensityMatching = async (payload = {}) =>
  (await api.post("/api/v1/causal/propensity-matching", payload)).data;

export const optimizeDynamicPricing = async (payload) =>
  (await api.post("/api/v1/pricing/optimize", payload)).data;

export const fetchPricingQuadrants = async () =>
  (await api.get("/api/v1/pricing/quadrants")).data;

export const checkDataDrift = async (datasetId) =>
  (await api.get("/api/v1/drift/check", { params: { dataset_id: datasetId } })).data;

export const detectDataDrift = async (payload) =>
  (await api.post("/api/v1/drift/detect", payload)).data;

