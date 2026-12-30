import { useEffect, useState, useCallback, useMemo } from "react";
import { Card, Table, Tag, Input, DatePicker, Button, Space, message } from "antd";
import { SearchOutlined, DownloadOutlined, ReloadOutlined } from "@ant-design/icons";
import dayjs from "dayjs";
import { useDispatch, useSelector } from "react-redux";
import { api } from "../../utils/api";
import { setLogs } from "../../store/adminSlice";
import { useTableScrollY } from "../../utils/useTableScrollY";
import { loadJSON, saveJSON } from "../../utils/filterStore";

const { RangePicker } = DatePicker;
const FMT = "YYYY-MM-DD";            // format gửi API + lưu localStorage (ISO — không đổi)
const DISPLAY = "DD-MM-YYYY";       // format hiển thị cho người dùng
const DISPLAY_DT = "DD-MM-YYYY HH:mm:ss";
const LS_KEY = "admin.logs.filters";
const today = () => dayjs().startOf("day");

export default function AdminLogs() {
  const dispatch = useDispatch();
  const logs = useSelector((s) => s.admin.logs);
  const total = useSelector((s) => s.admin.logsTotal);
  // Khôi phục bộ lọc đã lưu (nếu có); lần đầu → mặc định HÔM NAY
  const saved = useMemo(() => loadJSON(LS_KEY, null), []);
  const [loading, setLoading] = useState(true);
  const [page, setPage] = useState(1);
  const [perPage, setPerPage] = useState(saved?.perPage ?? 20);
  const [username, setUsername] = useState(saved?.username ?? "");
  const [range, setRange] = useState(() =>
    saved?.range?.[0] && saved?.range?.[1]
      ? [dayjs(saved.range[0]), dayjs(saved.range[1])]
      : [today(), today()],
  );
  const [tableRef, scrollY] = useTableScrollY();

  // Lưu bộ lọc để user quay lại không mất
  useEffect(() => {
    saveJSON(LS_KEY, {
      username,
      perPage,
      range: range?.[0] && range?.[1] ? [range[0].format(FMT), range[1].format(FMT)] : null,
    });
  }, [username, perPage, range]);

  const load = useCallback(async () => {
    setLoading(true);
    const params = new URLSearchParams({ page, per_page: perPage });
    if (username.trim()) params.set("username", username.trim());
    if (range?.[0]) params.set("from", range[0].format(FMT));
    if (range?.[1]) params.set("to", range[1].format(FMT));
    const { ok, data } = await api.get(`/api/admin/logs?${params.toString()}`);
    if (ok && data.success) dispatch(setLogs(data));
    else message.error("Không tải được lịch sử");
    setLoading(false);
  }, [page, perPage, username, range, dispatch]);

  useEffect(() => {
    load();
  }, [load]);

  const onSearch = () => {
    setPage(1);
    load();
  };

  const resetFilters = () => {
    setUsername("");
    setRange([today(), today()]);
    setPage(1);
  };

  const exportCsv = () => {
    if (!logs.length) return message.info("Không có dữ liệu để xuất");
    const header = ["uuid", "username", "ip", "status", "reason", "created_at"];
    const rows = logs.map((r) =>
      header.map((h) => `"${String(r[h] ?? "").replace(/"/g, '""')}"`).join(","),
    );
    const csv = [header.join(","), ...rows].join("\r\n");
    const blob = new Blob(["﻿" + csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `reset-logs-page${page}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const columns = [
    { title: "Thời gian", dataIndex: "created_at", key: "created_at", width: 180,
      render: (v) => (v ? dayjs(v).format(DISPLAY_DT) : "—") },
    { title: "Username", dataIndex: "username", key: "username", width: 200 },
    { title: "IP", dataIndex: "ip", key: "ip", width: 140 },
    {
      title: "Kết quả",
      dataIndex: "status",
      key: "status",
      width: 120,
      render: (v) =>
        v === "success" ? <Tag color="green">Thành công</Tag> : <Tag color="red">Thất bại</Tag>,
    },
    { title: "Lý do", dataIndex: "reason", key: "reason", render: (v) => v || "—" },
  ];

  return (
    <Card
      title="Lịch sử reset mật khẩu"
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
        <Input
          placeholder="Lọc theo username"
          prefix={<SearchOutlined />}
          allowClear
          value={username}
          onChange={(e) => setUsername(e.target.value)}
          onPressEnter={onSearch}
          style={{ width: 220 }}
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
          scroll={{ x: 780, y: scrollY }}
          pagination={{
            current: page,
            pageSize: perPage,
            total,
            showSizeChanger: true,
            pageSizeOptions: [20, 50, 100, 200],
            showTotal: (t) => `${t} bản ghi`,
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
