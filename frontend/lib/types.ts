/**
 * 与后端 app/schemas/schemas.py 中的 Pydantic 模型一一对应的前端类型定义。
 * 修改后端 schema 时请同步更新此文件。
 */

export interface Service {
  id: number;
  name: string;
  url: string;
  port: number;
  environment: string;
  status: string;
  response_time_ms: number;
  uptime_percent: number;
  cpu_usage: number;
  memory_usage: number;
  last_checked: string;
  created_at: string;
}

export interface ServiceCreateInput {
  name: string;
  url: string;
  port: number;
  environment?: string;
}

export interface ServiceUpdateInput {
  name?: string;
  url?: string;
  port?: number;
  status?: string;
  environment?: string;
}

export interface Deployment {
  id: number;
  service_id: number;
  version: string;
  environment: string;
  deployed_by: string;
  commit_hash: string | null;
  status: string;
  duration: number;
  log_output: string | null;
  created_at: string;
  completed_at: string | null;
  service_name: string | null;
}

export interface DeploymentCreateInput {
  service_id: number;
  version: string;
  environment?: string;
  deployed_by?: string;
  commit_hash?: string | null;
}

export interface LogEntry {
  id: number;
  service_id: number | null;
  level: string;
  message: string;
  source: string;
  created_at: string;
  service_name: string | null;
}

export interface Alert {
  id: number;
  service_id: number | null;
  severity: string;
  title: string;
  message: string;
  status: string;
  acknowledged_by: string | null;
  created_at: string;
  resolved_at: string | null;
  service_name: string | null;
}

export interface DashboardStats {
  total_services: number;
  healthy_services: number;
  degraded_services: number;
  unhealthy_services: number;
  total_deployments: number;
  successful_deployments: number;
  failed_deployments: number;
  active_alerts: number;
  critical_alerts: number;
  avg_response_time: number;
  avg_uptime: number;
}

export interface ServiceMetric {
  id: number;
  name: string;
  cpu_usage: number;
  memory_usage: number;
  response_time_ms: number;
}

export interface RecentActivity {
  logs: Pick<LogEntry, "id" | "level" | "message" | "created_at">[];
  deployments: Pick<Deployment, "id" | "version" | "status" | "created_at">[];
}

export interface ContainerInfo {
  id: string;
  name: string;
  image: string;
  status: string;
  state: string;
  ports: string;
  cpu_percent: number;
  memory_usage: string;
  created: string;
}

export interface SystemMetrics {
  cpu_percent: number;
  memory_total: number;
  memory_used: number;
  memory_percent: number;
  disk_total: number;
  disk_used: number;
  disk_percent: number;
  network_sent: number;
  network_recv: number;
}

// ── Fab 厂务动环与设备监控（fab-monitor 分支新增） ──────────────

export interface FabEquipment {
  id: number;
  equipment_code: string;
  name: string;
  equipment_type: string;
  area: string;
  state: "RUN" | "IDLE" | "DOWN" | "PM";
  vendor: string | null;
  model: string | null;
  last_state_change: string;
  created_at: string;
}

export interface FabMetric {
  id: number;
  device_code: string;
  metric: string;
  value: number;
  unit: string;
  collected_at: string;
}

export interface FabAlarm {
  id: number;
  alarm_no: string;
  device_code: string;
  metric: string;
  title: string;
  message: string;
  value: number | null;
  threshold_min: number | null;
  threshold_max: number | null;
  severity: string;
  status: "ACTIVE" | "ACKNOWLEDGED" | "DISPATCHED" | "RESOLVED" | "REVIEWED";
  escalated: boolean;
  escalated_at: string | null;
  acknowledged_by: string | null;
  acknowledged_at: string | null;
  dispatched_to: string | null;
  dispatched_at: string | null;
  work_order_id: number | null;
  resolution: string | null;
  resolved_by: string | null;
  resolved_at: string | null;
  reviewed_by: string | null;
  review_note: string | null;
  reviewed_at: string | null;
  created_at: string;
}

export interface FabWorkOrder {
  id: number;
  order_no: string;
  alarm_id: number | null;
  title: string;
  device_code: string | null;
  assignee: string;
  priority: string;
  status: "OPEN" | "IN_PROGRESS" | "DONE";
  description: string | null;
  resolution: string | null;
  created_at: string;
  updated_at: string;
  closed_at: string | null;
}

export interface FabAsset {
  id: number;
  asset_code: string;
  name: string;
  asset_type: string;
  vendor: string | null;
  model: string | null;
  location: string | null;
  owner: string | null;
  ip_address: string | null;
  status: string;
  purchase_date: string | null;
  remark: string | null;
  created_at: string;
  updated_at: string;
}

export interface InspectionReport {
  id: number;
  report_no: string;
  title: string;
  shift: string;
  inspector: string;
  summary: string;
  content: string;
  created_at: string;
}

export interface FabOverview {
  equipment_total: number;
  equipment_states: Record<string, number>;
  open_alarms: number;
  critical_open_alarms: number;
  open_work_orders: number;
  asset_total: number;
  assets_by_type: Record<string, number>;
  latest_metrics: FabMetric[];
  last_report: InspectionReport | null;
}

export interface FabNotification {
  id: number;
  alarm_id: number | null;
  alarm_no: string | null;
  event_type: string;
  channel: string;
  target: string | null;
  payload: string;
  status: "SUCCESS" | "FAILED" | "SKIPPED";
  attempts: number;
  response_code: number | null;
  error: string | null;
  created_at: string;
}

export interface FabTrendBucket {
  bucket_start: string;
  count: number;
  avg: number;
  min: number;
  max: number;
}

export interface FabTrend {
  device_code: string | null;
  metric: string | null;
  hours: number;
  bucket: string;
  since: string;
  sample_count: number;
  thresholds: Array<{
    metric: string;
    label: string;
    min_value: number | null;
    max_value: number | null;
    severity: string;
  }>;
  buckets: FabTrendBucket[];
}
