"use client";

import { useCallback, useEffect, useState } from "react";
import { Activity, AlertTriangle, Bell, ClipboardList, Clock, Factory, Gauge, RefreshCw } from "lucide-react";
import { api } from "@/lib/api";
import { Sidebar } from "@/components/Sidebar";
import { StatCard, StatusBadge } from "@/components/cards";
import type {
  FabAlarm,
  FabAsset,
  FabEquipment,
  FabMetric,
  FabNotification,
  FabOverview,
  FabWorkOrder,
  InspectionReport,
} from "@/lib/types";

const DEVICE_LABELS: Record<string, string> = {
  "TH-01": "温湿度传感器 TH-01",
  "UPS-01": "UPS 电源 UPS-01",
  "CRAC-01": "精密空调 CRAC-01",
};

const METRIC_LABELS: Record<string, string> = {
  temperature: "温度",
  humidity: "湿度",
  load_percent: "负载率",
  battery_voltage: "电池电压",
  supply_temp: "送风温度",
  return_temp: "回风温度",
  equipment_state: "设备状态",
};

function labelMetric(metric: string) {
  return METRIC_LABELS[metric] || metric;
}

export default function FabPage() {
  const [overview, setOverview] = useState<FabOverview | null>(null);
  const [equipment, setEquipment] = useState<FabEquipment[]>([]);
  const [alarms, setAlarms] = useState<FabAlarm[]>([]);
  const [orders, setOrders] = useState<FabWorkOrder[]>([]);
  const [assets, setAssets] = useState<FabAsset[]>([]);
  const [metrics, setMetrics] = useState<FabMetric[]>([]);
  const [notifications, setNotifications] = useState<FabNotification[]>([]);
  const [report, setReport] = useState<InspectionReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [message, setMessage] = useState("");
  const [statusFilter, setStatusFilter] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [ov, eq, al, wo, as, mt, nf] = await Promise.all([
        api.fabOverview(),
        api.fabEquipment(),
        api.fabAlarms({ status: statusFilter || undefined }),
        api.fabWorkOrders(),
        api.fabAssets(),
        api.fabMetrics(12),
        api.fabNotifications({ limit: 8 }),
      ]);
      setOverview(ov);
      setEquipment(eq);
      setAlarms(al);
      setOrders(wo);
      setAssets(as);
      setMetrics(mt);
      setNotifications(nf);
      if (ov.last_report) setReport(ov.last_report);
    } catch (e) {
      console.error(e);
      setMessage("加载失败，请确认后端已启动（http://localhost:8000）");
    } finally {
      setLoading(false);
    }
  }, [statusFilter]);

  useEffect(() => {
    load();
  }, [load]);

  async function runAction(fn: () => Promise<unknown>, okMsg: string) {
    try {
      await fn();
      setMessage(okMsg);
      await load();
    } catch (e) {
      setMessage(`操作失败：${e instanceof Error ? e.message : String(e)}`);
    }
  }

  function handleChangeState(eq: FabEquipment, state: FabEquipment["state"]) {
    runAction(() => api.changeEquipmentState(eq.id, state), `设备 ${eq.equipment_code} 已切换为 ${state}`);
  }

  function handleAck(alarm: FabAlarm) {
    const operator = window.prompt("确认人：", "运维值班");
    if (operator === null) return;
    runAction(() => api.fabAckAlarm(alarm.id, operator), `告警 ${alarm.alarm_no} 已确认`);
  }

  function handleDispatch(alarm: FabAlarm) {
    const assignee = window.prompt("派单处理人：", "设备工程师-王工");
    if (!assignee) return;
    runAction(
      () => api.fabDispatchAlarm(alarm.id, assignee, "HIGH"),
      `告警 ${alarm.alarm_no} 已派单给 ${assignee}`
    );
  }

  function handleResolve(alarm: FabAlarm) {
    const resolution = window.prompt("处理措施 / 解决说明：", "现场排查并处理完成，指标恢复正常");
    if (!resolution) return;
    runAction(() => api.fabResolveAlarm(alarm.id, resolution), `告警 ${alarm.alarm_no} 已解决`);
  }

  function handleReview(alarm: FabAlarm) {
    const note = window.prompt("复盘结论：", "根因已定位，已纳入改善计划");
    if (!note) return;
    runAction(() => api.fabReviewAlarm(alarm.id, note), `告警 ${alarm.alarm_no} 已复盘闭环`);
  }

  async function handleSlaScan() {
    try {
      const res = await api.fabSlaScan();
      setMessage(
        res.count > 0
          ? `SLA 扫描完成：${res.count} 条超时未确认告警已升级为 critical`
          : "SLA 扫描完成：无超时未确认告警"
      );
      await load();
    } catch (e) {
      setMessage(`SLA 扫描失败：${e instanceof Error ? e.message : String(e)}`);
    }
  }

  async function handleGenerateReport() {
    try {
      const rep = await api.generateInspection("运维值班", "白班");
      setReport(rep);
      setMessage(`巡检 SOP 报告已生成：${rep.report_no}`);
      await load();
    } catch (e) {
      setMessage(`生成失败：${e instanceof Error ? e.message : String(e)}`);
    }
  }

  const states = overview?.equipment_states || {};

  return (
    <div className="flex h-screen overflow-hidden">
      <Sidebar />
      <main className="flex-1 overflow-y-auto p-6">
        <header className="flex items-center justify-between mb-6">
          <div>
            <h1 className="text-2xl font-bold text-white flex items-center gap-2">
              <Factory size={22} className="text-df-primary" /> 厂务动环与设备监控
            </h1>
            <p className="text-gray-400 text-sm mt-1">
              设备状态 RUN/IDLE/DOWN/PM · 温湿度 / UPS / 精密空调 · 告警闭环 · 巡检 SOP · CMDB（动环数据为模拟采集）
            </p>
          </div>
          <div className="flex items-center gap-2">
            <button className="btn btn-ghost flex items-center gap-1" onClick={handleSlaScan}>
              <Clock size={14} /> SLA 扫描
            </button>
            <button
              className="btn btn-ghost flex items-center gap-1"
              onClick={() => runAction(() => api.fabSimulateMetrics(false), "已生成一轮模拟动环采样")}
            >
              <RefreshCw size={14} /> 模拟采集
            </button>
            <button
              className="btn btn-primary flex items-center gap-1"
              onClick={() => runAction(() => api.fabSimulateMetrics(true), "已注入越限采样并触发阈值告警")}
            >
              <AlertTriangle size={14} /> 模拟越限告警
            </button>
          </div>
        </header>

        {message && (
          <div className="mb-4 text-sm text-df-primary bg-df-primary/10 border border-df-primary/30 rounded-lg px-4 py-2">
            {message}
          </div>
        )}

        <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-6">
          <StatCard
            label="设备总数"
            value={overview?.equipment_total ?? "-"}
            sub={`RUN ${states.RUN ?? 0} · IDLE ${states.IDLE ?? 0} · DOWN ${states.DOWN ?? 0} · PM ${states.PM ?? 0}`}
            accent="cyan"
            icon={<Gauge size={20} />}
          />
          <StatCard
            label="未闭环告警"
            value={overview?.open_alarms ?? "-"}
            sub={`严重 ${overview?.critical_open_alarms ?? 0} 条`}
            accent={(overview?.open_alarms ?? 0) > 0 ? "red" : "green"}
            icon={<AlertTriangle size={20} />}
          />
          <StatCard
            label="进行中工单"
            value={overview?.open_work_orders ?? "-"}
            sub="派单后自动生成"
            accent="yellow"
            icon={<ClipboardList size={20} />}
          />
          <StatCard
            label="CMDB 资产"
            value={overview?.asset_total ?? "-"}
            sub={`设备 ${overview?.assets_by_type?.EQUIPMENT ?? 0} · 服务器 ${overview?.assets_by_type?.SERVER ?? 0} · 网络 ${overview?.assets_by_type?.NETWORK ?? 0} · 动环 ${overview?.assets_by_type?.ENV ?? 0}`}
            accent="primary"
            icon={<Activity size={20} />}
          />
        </div>

        <div className="grid grid-cols-1 xl:grid-cols-2 gap-6 mb-6">
          {/* 设备状态 */}
          <section className="card">
            <h2 className="font-semibold text-white mb-3">设备状态（RUN / IDLE / DOWN / PM）</h2>
            <div className="space-y-2">
              {equipment.map((eq) => (
                <div key={eq.id} className="flex items-center justify-between bg-df-bg rounded-lg px-3 py-2">
                  <div>
                    <div className="text-sm text-white">
                      {eq.equipment_code} · {eq.name}
                    </div>
                    <div className="text-xs text-gray-500">
                      {eq.equipment_type} · {eq.area} · 最近变更 {new Date(eq.last_state_change).toLocaleString()}
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <StatusBadge status={eq.state} />
                    <select
                      className="bg-df-bg border border-df-border rounded px-2 py-1 text-xs"
                      value={eq.state}
                      onChange={(e) => handleChangeState(eq, e.target.value as FabEquipment["state"])}
                    >
                      <option value="RUN">RUN</option>
                      <option value="IDLE">IDLE</option>
                      <option value="DOWN">DOWN</option>
                      <option value="PM">PM</option>
                    </select>
                  </div>
                </div>
              ))}
              {equipment.length === 0 && !loading && <p className="text-gray-500 text-sm">暂无设备</p>}
            </div>
          </section>

          {/* 动环指标 */}
          <section className="card">
            <h2 className="font-semibold text-white mb-3">动环指标（模拟采集：温湿度 / UPS / 精密空调）</h2>
            <div className="space-y-2">
              {metrics.map((m) => (
                <div key={m.id} className="flex items-center justify-between bg-df-bg rounded-lg px-3 py-2 text-sm">
                  <div>
                    <span className="text-white">{DEVICE_LABELS[m.device_code] || m.device_code}</span>
                    <span className="text-gray-400"> · {labelMetric(m.metric)}</span>
                  </div>
                  <div className="text-right">
                    <span className="text-df-accent font-semibold">
                      {m.value} {m.unit}
                    </span>
                    <div className="text-xs text-gray-500">{new Date(m.collected_at).toLocaleString()}</div>
                  </div>
                </div>
              ))}
              {metrics.length === 0 && !loading && <p className="text-gray-500 text-sm">暂无动环采样</p>}
            </div>
          </section>
        </div>

        {/* 告警闭环 */}
        <section className="card mb-6">
          <div className="flex items-center justify-between mb-3">
            <h2 className="font-semibold text-white">告警闭环（确认 → 派单 → 解决 → 复盘）</h2>
            <select
              className="bg-df-bg border border-df-border rounded px-3 py-1.5 text-sm"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
            >
              <option value="">全部状态</option>
              <option value="ACTIVE">ACTIVE</option>
              <option value="ACKNOWLEDGED">ACKNOWLEDGED</option>
              <option value="DISPATCHED">DISPATCHED</option>
              <option value="RESOLVED">RESOLVED</option>
              <option value="REVIEWED">REVIEWED</option>
            </select>
          </div>
          <div className="space-y-2">
            {alarms.map((a) => (
              <div key={a.id} className="flex items-start justify-between gap-4 bg-df-bg rounded-lg px-4 py-3">
                <div className="flex-1">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="font-semibold text-white">{a.title}</span>
                    <StatusBadge status={a.severity} />
                    <StatusBadge status={a.status} />
                    {a.escalated && <span className="badge bg-red-500/20 text-red-300">SLA 超时升级</span>}
                  </div>
                  <p className="text-sm text-gray-400 mt-1">{a.message}</p>
                  <p className="text-xs text-gray-500 mt-1">
                    {a.alarm_no} · {a.device_code} · {labelMetric(a.metric)} ·{" "}
                    {new Date(a.created_at).toLocaleString()}
                    {a.acknowledged_by && ` · 确认人 ${a.acknowledged_by}`}
                    {a.dispatched_to && ` · 派单 ${a.dispatched_to}`}
                    {a.reviewed_by && ` · 复盘 ${a.reviewed_by}`}
                  </p>
                  {a.resolution && <p className="text-xs text-gray-500 mt-0.5">解决说明：{a.resolution}</p>}
                  {a.review_note && <p className="text-xs text-gray-500 mt-0.5">复盘：{a.review_note}</p>}
                </div>
                <div className="flex flex-col gap-1.5 shrink-0">
                  {a.status === "ACTIVE" && (
                    <button className="btn btn-ghost text-xs py-1" onClick={() => handleAck(a)}>确认</button>
                  )}
                  {a.status === "ACKNOWLEDGED" && (
                    <button className="btn btn-ghost text-xs py-1" onClick={() => handleDispatch(a)}>派单</button>
                  )}
                  {a.status === "DISPATCHED" && (
                    <button className="btn btn-ghost text-xs py-1" onClick={() => handleResolve(a)}>解决</button>
                  )}
                  {a.status === "RESOLVED" && (
                    <button className="btn btn-ghost text-xs py-1" onClick={() => handleReview(a)}>复盘</button>
                  )}
                </div>
              </div>
            ))}
            {alarms.length === 0 && !loading && <p className="text-gray-500 text-sm">暂无告警</p>}
          </div>
        </section>

        {/* 通知记录 */}
        <section className="card mb-6">
          <h2 className="font-semibold text-white mb-3 flex items-center gap-2">
            <Bell size={16} className="text-df-primary" /> 告警通知记录（Webhook · 未配置时 SKIPPED）
          </h2>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
            {notifications.map((n) => (
              <div key={n.id} className="bg-df-bg rounded-lg px-3 py-2 text-sm">
                <div className="flex items-center justify-between">
                  <span className="text-white">
                    {n.alarm_no || "-"} · {n.event_type}
                  </span>
                  <StatusBadge
                    status={n.status === "SUCCESS" ? "success" : n.status === "FAILED" ? "failed" : "unknown"}
                  />
                </div>
                <div className="text-xs text-gray-500 mt-1">
                  {n.status} · 尝试 {n.attempts} 次 · HTTP {n.response_code ?? "-"} ·{" "}
                  {n.error || n.target || "未配置 webhook"}
                </div>
              </div>
            ))}
            {notifications.length === 0 && !loading && (
              <p className="text-gray-500 text-sm">暂无通知记录</p>
            )}
          </div>
        </section>

        <div className="grid grid-cols-1 xl:grid-cols-2 gap-6 mb-6">
          {/* 派单工单 */}
          <section className="card">
            <h2 className="font-semibold text-white mb-3">派单工单</h2>
            <div className="space-y-2">
              {orders.slice(0, 8).map((o) => (
                <div key={o.id} className="bg-df-bg rounded-lg px-3 py-2 text-sm">
                  <div className="flex items-center justify-between">
                    <span className="text-white">{o.order_no} · {o.title}</span>
                    <StatusBadge status={o.status} />
                  </div>
                  <div className="text-xs text-gray-500 mt-1">
                    处理人 {o.assignee} · 优先级 {o.priority} · 设备 {o.device_code || "-"}
                  </div>
                </div>
              ))}
              {orders.length === 0 && !loading && <p className="text-gray-500 text-sm">暂无工单</p>}
            </div>
          </section>

          {/* 巡检 SOP */}
          <section className="card">
            <div className="flex items-center justify-between mb-3">
              <h2 className="font-semibold text-white">巡检 SOP 报告（自动生成）</h2>
              <button className="btn btn-primary text-xs py-1.5" onClick={handleGenerateReport}>
                生成巡检报告
              </button>
            </div>
            {report ? (
              <>
                <p className="text-xs text-gray-400 mb-2">
                  {report.report_no} · {report.shift} · {report.inspector} ·{" "}
                  {new Date(report.created_at).toLocaleString()}
                </p>
                <pre className="text-xs text-gray-300 bg-df-bg rounded-lg p-3 overflow-auto max-h-72 whitespace-pre-wrap">
                  {report.content}
                </pre>
              </>
            ) : (
              <p className="text-gray-500 text-sm">尚未生成巡检报告，点击右上角按钮生成。</p>
            )}
          </section>
        </div>

        {/* CMDB 资产台账 */}
        <section className="card">
          <h2 className="font-semibold text-white mb-3">CMDB 资产台账</h2>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-gray-400 text-left border-b border-df-border">
                  <th className="py-2 pr-3">资产编号</th>
                  <th className="py-2 pr-3">名称</th>
                  <th className="py-2 pr-3">类型</th>
                  <th className="py-2 pr-3">位置</th>
                  <th className="py-2 pr-3">负责人</th>
                  <th className="py-2 pr-3">IP</th>
                  <th className="py-2 pr-3">状态</th>
                </tr>
              </thead>
              <tbody>
                {assets.map((asset) => (
                  <tr key={asset.id} className="border-b border-df-border/50">
                    <td className="py-2 pr-3 text-white">{asset.asset_code}</td>
                    <td className="py-2 pr-3">{asset.name}</td>
                    <td className="py-2 pr-3">{asset.asset_type}</td>
                    <td className="py-2 pr-3">{asset.location || "-"}</td>
                    <td className="py-2 pr-3">{asset.owner || "-"}</td>
                    <td className="py-2 pr-3">{asset.ip_address || "-"}</td>
                    <td className="py-2 pr-3">{asset.status}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </main>
    </div>
  );
}
