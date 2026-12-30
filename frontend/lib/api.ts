"use client";

import type {
  Alert,
  ContainerInfo,
  DashboardStats,
  Deployment,
  DeploymentCreateInput,
  FabAlarm,
  FabAsset,
  FabEquipment,
  FabMetric,
  FabNotification,
  FabOverview,
  FabTrend,
  FabWorkOrder,
  InspectionReport,
  LogEntry,
  RecentActivity,
  Service,
  ServiceCreateInput,
  ServiceMetric,
  ServiceUpdateInput,
  SystemMetrics,
} from "./types";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!res.ok) {
    const err = await res.text();
    throw new Error(`API ${res.status}: ${err}`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  // Dashboard
  dashboardStats: () => request<DashboardStats>("/api/dashboard/stats"),
  serviceMetrics: () => request<ServiceMetric[]>("/api/dashboard/service-metrics"),
  recentActivity: () => request<RecentActivity>("/api/dashboard/recent-activity"),

  // Services
  listServices: () => request<Service[]>("/api/services"),
  getService: (id: number) => request<Service>(`/api/services/${id}`),
  createService: (data: ServiceCreateInput) =>
    request<Service>("/api/services", { method: "POST", body: JSON.stringify(data) }),
  updateService: (id: number, data: ServiceUpdateInput) =>
    request<Service>(`/api/services/${id}`, { method: "PATCH", body: JSON.stringify(data) }),
  deleteService: (id: number) =>
    request<void>(`/api/services/${id}`, { method: "DELETE" }),
  healthCheck: (id: number) =>
    request<Service>(`/api/services/${id}/health-check`, { method: "POST" }),

  // Deployments
  listDeployments: (limit = 50) => request<Deployment[]>(`/api/deployments?limit=${limit}`),
  deploymentStats: () => request<Record<string, number>>("/api/deployments/stats"),
  createDeployment: (data: DeploymentCreateInput) =>
    request<Deployment>("/api/deployments", { method: "POST", body: JSON.stringify(data) }),
  rollbackDeployment: (id: number) =>
    request<Deployment>(`/api/deployments/${id}/rollback`, { method: "POST" }),

  // Logs
  listLogs: (params?: { level?: string; service_id?: number; limit?: number }) => {
    const qs = new URLSearchParams();
    if (params?.level) qs.set("level", params.level);
    if (params?.service_id) qs.set("service_id", String(params.service_id));
    if (params?.limit) qs.set("limit", String(params.limit));
    const q = qs.toString();
    return request<LogEntry[]>(`/api/logs${q ? `?${q}` : ""}`);
  },
  createLog: (data: Omit<LogEntry, "id" | "created_at" | "service_name">) =>
    request<LogEntry>("/api/logs", { method: "POST", body: JSON.stringify(data) }),

  // Alerts
  listAlerts: (params?: { status?: string; severity?: string }) => {
    const qs = new URLSearchParams();
    if (params?.status) qs.set("status", params.status);
    if (params?.severity) qs.set("severity", params.severity);
    const q = qs.toString();
    return request<Alert[]>(`/api/alerts${q ? `?${q}` : ""}`);
  },
  createAlert: (data: Omit<Alert, "id" | "status" | "acknowledged_by" | "created_at" | "resolved_at" | "service_name">) =>
    request<Alert>("/api/alerts", { method: "POST", body: JSON.stringify(data) }),
  updateAlert: (id: number, data: { status?: string; acknowledged_by?: string }) =>
    request<Alert>(`/api/alerts/${id}`, { method: "PATCH", body: JSON.stringify(data) }),
  deleteAlert: (id: number) =>
    request<void>(`/api/alerts/${id}`, { method: "DELETE" }),

  // Containers
  listContainers: () => request<ContainerInfo[]>("/api/containers"),
  containerAction: (id: string, action: string) =>
    request<{ id: string; action: string; result?: string; error?: string }>(
      `/api/containers/${id}/${action}`,
      { method: "POST" }
    ),
  systemMetrics: () => request<SystemMetrics>("/api/containers/system-metrics"),

  // ── Fab 厂务动环与设备监控 ─────────────────────────────
  fabOverview: () => request<FabOverview>("/api/fab/overview"),
  fabEquipment: () => request<FabEquipment[]>("/api/fab/equipment"),
  changeEquipmentState: (id: number, state: FabEquipment["state"]) =>
    request<FabEquipment>(`/api/fab/equipment/${id}/state`, {
      method: "PATCH",
      body: JSON.stringify({ state }),
    }),
  fabAlarms: (params?: { status?: string; device_code?: string }) => {
    const qs = new URLSearchParams();
    if (params?.status) qs.set("status", params.status);
    if (params?.device_code) qs.set("device_code", params.device_code);
    const q = qs.toString();
    return request<FabAlarm[]>(`/api/fab/alarms${q ? `?${q}` : ""}`);
  },
  fabAckAlarm: (id: number, operator = "运维值班") =>
    request<FabAlarm>(`/api/fab/alarms/${id}/ack`, {
      method: "POST",
      body: JSON.stringify({ operator }),
    }),
  fabDispatchAlarm: (id: number, assignee: string, priority = "MEDIUM") =>
    request<FabAlarm>(`/api/fab/alarms/${id}/dispatch`, {
      method: "POST",
      body: JSON.stringify({ assignee, priority }),
    }),
  fabResolveAlarm: (id: number, resolution: string, operator = "运维值班") =>
    request<FabAlarm>(`/api/fab/alarms/${id}/resolve`, {
      method: "POST",
      body: JSON.stringify({ resolution, operator }),
    }),
  fabReviewAlarm: (id: number, review_note: string, reviewer = "运维主管") =>
    request<FabAlarm>(`/api/fab/alarms/${id}/review`, {
      method: "POST",
      body: JSON.stringify({ review_note, reviewer }),
    }),
  fabWorkOrders: (status?: string) =>
    request<FabWorkOrder[]>(`/api/fab/work-orders${status ? `?status=${status}` : ""}`),
  fabAssets: () => request<FabAsset[]>("/api/fab/assets"),
  fabMetrics: (limit = 50) => request<FabMetric[]>(`/api/fab/metrics?limit=${limit}`),
  fabSimulateMetrics: (injectBreach = false) =>
    request<{ simulated: boolean; count: number }>("/api/fab/simulate/metrics", {
      method: "POST",
      body: JSON.stringify({ inject_breach: injectBreach }),
    }),
  generateInspection: (inspector = "运维值班", shift = "白班") =>
    request<InspectionReport>("/api/fab/inspections/generate", {
      method: "POST",
      body: JSON.stringify({ inspector, shift }),
    }),
  fabInspections: () => request<InspectionReport[]>("/api/fab/inspections"),
  fabSlaScan: () =>
    request<{
      scanned_at: string;
      sla_minutes: number;
      count: number;
      escalated: Array<{
        id: number;
        alarm_no: string;
        previous_severity: string;
        severity: string;
      }>;
    }>("/api/fab/alarms/sla/scan", { method: "POST" }),
  fabNotifications: (params?: { alarm_id?: number; status?: string; limit?: number }) => {
    const qs = new URLSearchParams();
    if (params?.alarm_id) qs.set("alarm_id", String(params.alarm_id));
    if (params?.status) qs.set("status", params.status);
    if (params?.limit) qs.set("limit", String(params.limit));
    const q = qs.toString();
    return request<FabNotification[]>(`/api/fab/notifications${q ? `?${q}` : ""}`);
  },
  fabMetricsTrend: (params: {
    device_code?: string;
    metric?: string;
    hours?: number;
    bucket?: "5min" | "15min" | "hour";
  }) => {
    const qs = new URLSearchParams();
    if (params.device_code) qs.set("device_code", params.device_code);
    if (params.metric) qs.set("metric", params.metric);
    if (params.hours) qs.set("hours", String(params.hours));
    if (params.bucket) qs.set("bucket", params.bucket);
    return request<FabTrend>(`/api/fab/metrics/trend?${qs.toString()}`);
  },
};

export { API_BASE };
