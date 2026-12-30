import { useEffect, useState, useCallback, useMemo } from "react";
import { Card, Table, Tag, Input, DatePicker, Button, Space, Select, Tooltip, message } from "antd";
import { SearchOutlined, DownloadOutlined, ReloadOutlined } from "@ant-design/icons";
import dayjs from "dayjs";
import { api } from "../../utils/api";
import { useTableScrollY } from "../../utils/useTableScrollY";
import { loadJSON, saveJSON } from "../../utils/filterStore";

const { RangePicker } = DatePicker;
const FMT = "YYYY-MM-DD";            // format gửi API + lưu localStorage (ISO — không đổi)
const DISPLAY = "DD-MM-YYYY";       // format hiển thị cho người dùng
const DISPLAY_DT = "DD-MM-YYYY HH:mm:ss";
const LS_KEY = "admin.audit.filters";
const today = () => dayjs().startOf("day");

// Nhãn tiếng Việt cho mã sự kiện
const EVENT_LABELS = {
  "system.startup": "Khởi động hệ thống",
  "admin.login": "Đăng nhập admin",
  "admin.logout": "Đăng xuất admin",
  "admin.session_timeout": "Hết phiên (nhàn rỗi)",
  "access.denied_ip": "Chặn truy cập (IP)",
  "access.denied_auth": "Chặn truy cập (phiên)",
  "otp.request": "Yêu cầu OTP",
  "otp.verify": "Xác thực OTP",
  "password.reset": "Reset mật khẩu",
  "password.change": "Tự đổi mật khẩu",
  "reset_link.request": "Yêu cầu link đổi MK",
  "reset_link.admin_send": "Admin gửi link đổi MK",
  "cache.refresh": "Làm mới cache AD",
  "settings.update": "Đổi cấu hình",
  "notify.run": "Chạy nhắc hết hạn",
  "email.notify_sent": "Gửi email nhắc hạn",
};

const STATUS_TAG = {
  success: { color: "green", text: "Thành công" },
  fail: { color: "red", text: "Thất bại" },
  warn: { color: "orange", text: "Cảnh báo" },
  info: { color: "blue", text: "Thông tin" },
};

const eventLabel = (e) => EVENT_LABELS[e] || e;

export default function AdminAudit() {
  const [logs, setLogs] = useState([]);
  const [total, setTotal] = useState(0);
  const [events, setEvents] = useState([]);
  const [loading, setLoading] = useState(true);
  // Khôi phục bộ lọc đã lưu (nếu có); lần đầu → mặc định HÔM NAY
  const saved = useMemo(() => loadJSON(LS_KEY, null), []);
  const [page, setPage] = useState(1);
  const [perPage, setPerPage] = useState(saved?.perPage ?? 20);
  const [event, setEvent] = useState(saved?.event ?? "");
  const [actor, setActor] = useState(saved?.actor ?? "");
  const [status, setStatus] = useState(saved?.status ?? "");
  const [q, setQ] = useState(saved?.q ?? "");
  const [range, setRange] = useState(() =>
    saved?.range?.[0] && saved?.range?.[1]
      ? [dayjs(saved.range[0]), dayjs(saved.range[1])]
      : [today(), today()],
  );
  const [tableRef, scrollY] = useTableScrollY();

  // Lưu bộ lọc để user quay lại không mất
  useEffect(() => {
    saveJSON(LS_KEY, {
      event,
      actor,
      status,
      q,
      perPage,
      range: range?.[0] && range?.[1] ? [range[0].format(FMT), range[1].format(FMT)] : null,
    });
  }, [event, actor, status, q, perPage, range]);

  const load = useCallback(async () => {
    setLoading(true);
    const params = new URLSearchParams({ page, per_page: perPage });
    if (event) params.set("event", event);
    if (actor.trim()) params.set("actor", actor.trim());
    if (status) params.set("status", status);
    if (q.trim()) params.set("q", q.trim());
    if (range?.[0]) params.set("from", range[0].format(FMT));
    if (range?.[1]) params.set("to", range[1].format(FMT));
    const { ok, data } = await api.get(`/api/admin/audit-logs?${params.toString()}`);
    if (ok && data.success) {
      setLogs(data.logs);
      setTotal(data.total);
      setEvents(data.events || []);
    } else {
      message.error("Không tải được nhật ký hệ thống");
    }
    setLoading(false);
  }, [page, perPage, event, actor, status, q, range]);

  useEffect(() => {
    load();
  }, [load]);

  const onSearch = () => {
    setPage(1);
    load();
  };

  const resetFilters = () => {
    setEvent("");
    setActor("");
    setStatus("");
    setQ("");
    setRange([today(), today()]);
    setPage(1);
  };

  const exportCsv = () => {
    if (!logs.length) return message.info("Không có dữ liệu để xuất");
    const header = ["uuid", "created_at", "event", "actor", "target", "ip", "status", "detail"];
    const rows = logs.map((r) =>
      header.map((h) => `"${String(r[h] ?? "").replace(/"/g, '""')}"`).join(","),
    );
    const csv = [header.join(","), ...rows].join("\r\n");
    const blob = new Blob(["﻿" + csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `audit-logs-page${page}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const columns = [
    { title: "Thời gian", dataIndex: "created_at", key: "created_at", width: 170, fixed: "left",
      render: (v) => (v ? dayjs(v).format(DISPLAY_DT) : "—") },
    {
      title: "Sự kiện",
      dataIndex: "event",
      key: "event",
      width: 190,
      render: (v) => <Tooltip title={v}>{eventLabel(v)}</Tooltip>,
    },
    { title: "Người/nguồn", dataIndex: "actor", key: "actor", width: 140, render: (v) => v || "—" },
    { title: "Đối tượng", dataIndex: "target", key: "target", width: 160, render: (v) => v || "—" },
    { title: "IP", dataIndex: "ip", key: "ip", width: 120, render: (v) => v || "—" },
    {
      title: "Kết quả",
      dataIndex: "status",
      key: "status",
      width: 110,
      render: (v) => {
        const s = STATUS_TAG[v] || { color: "default", text: v };
        return <Tag color={s.color}>{s.text}</Tag>;
      },
    },
    { title: "Chi tiết", dataIndex: "detail", key: "detail", render: (v) => v || "—" },
  ];

  return (
    <Card
      title="Nhật ký hệ thống"
      style={{ height: "100%", display: "flex", flexDirection: "column" }}
      styles={{
        body: {
          padding: 0,
          flex: 1,
          minHeight: 0,
          display: "flex",
          flexDirection: "column",
          overflow: "hidden",
        },
      }}
      extra={
        <Space>
          <Button icon={<ReloadOutlined />} onClick={load}>
            Tải lại
          </Button>
          <Button icon={<DownloadOutlined />} onClick={exportCsv}>
            Xuất CSV (trang hiện tại)
          </Button>
        </Space>
      }
    >
      <Space style={{ margin: "12px 12px 16px" }} wrap>
        <Select
          placeholder="Loại sự kiện"
          allowClear
          value={event || undefined}
          onChange={(v) => setEvent(v || "")}
          style={{ width: 210 }}
          options={events.map((e) => ({ value: e, label: eventLabel(e) }))}
        />
        <Select
          placeholder="Kết quả"
          allowClear
          value={status || undefined}
          onChange={(v) => setStatus(v || "")}
          style={{ width: 150 }}
          options={[
            { value: "success", label: "Thành công" },
            { value: "fail", label: "Thất bại" },
            { value: "warn", label: "Cảnh báo" },
            { value: "info", label: "Thông tin" },
          ]}
        />
        <Input
          placeholder="Người/nguồn"
          prefix={<SearchOutlined />}
          allowClear
          value={actor}
          onChange={(e) => setActor(e.target.value)}
          onPressEnter={onSearch}
          style={{ width: 170 }}
        />
        <Input
          placeholder="Từ khóa (đối tượng/chi tiết)"
          prefix={<SearchOutlined />}
          allowClear
          value={q}
          onChange={(e) => setQ(e.target.value)}
          onPressEnter={onSearch}
          style={{ width: 230 }}
        />
        <RangePicker
          format={DISPLAY}
          allowClear
          value={range}
          onChange={(v) => setRange(v || [])}
          placeholder={["Từ ngày", "Đến ngày"]}
        />
        <Button type="primary" onClick={onSearch}>
          Lọc
        </Button>
        <Button onClick={resetFilters}>Về hôm nay</Button>
      </Space>
      <div ref={tableRef} style={{ flex: 1, minHeight: 0, padding: "0 12px 12px" }}>
        <Table
          rowKey="uuid"
          loading={loading}
          columns={columns}
          dataSource={logs}
          size="small"
          scroll={{ x: 1100, y: scrollY }}
          pagination={{
            current: page,
            pageSize: perPage,
            total,
            showSizeChanger: true,
            pageSizeOptions: [20, 50, 100, 200, 500],
            showTotal: (t) => `${t} sự kiện`,
            onChange: (p, ps) => {
              setPage(p);
              setPerPage(ps);
            },
          }}
        />
      </div>
    </Card>
  );
}
