import { useEffect, useState, useCallback } from "react";
import { Card, Table, Tag, Input, DatePicker, Button, Space, message } from "antd";
import { SearchOutlined, DownloadOutlined } from "@ant-design/icons";
import { useDispatch, useSelector } from "react-redux";
import { api } from "../../utils/api";
import { setLogs } from "../../store/adminSlice";

export default function AdminLogs() {
  const dispatch = useDispatch();
  const logs = useSelector((s) => s.admin.logs);
  const total = useSelector((s) => s.admin.logsTotal);
  const [loading, setLoading] = useState(true);
  const [page, setPage] = useState(1);
  const [perPage, setPerPage] = useState(50);
  const [username, setUsername] = useState("");
  const [date, setDate] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    const params = new URLSearchParams({ page, per_page: perPage });
    if (username.trim()) params.set("username", username.trim());
    if (date) params.set("date", date);
    const { ok, data } = await api.get(`/api/admin/logs?${params.toString()}`);
    if (ok && data.success) dispatch(setLogs(data));
    else message.error("Không tải được lịch sử");
    setLoading(false);
  }, [page, perPage, username, date, dispatch]);

  useEffect(() => {
    load();
  }, [load]);

  const onSearch = () => {
    setPage(1);
    load();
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
    { title: "Thời gian", dataIndex: "created_at", key: "created_at", width: 180 },
    { title: "Username", dataIndex: "username", key: "username" },
    { title: "IP", dataIndex: "ip", key: "ip" },
    {
      title: "Kết quả",
      dataIndex: "status",
      key: "status",
      render: (v) =>
        v === "success" ? <Tag color="green">Thành công</Tag> : <Tag color="red">Thất bại</Tag>,
    },
    { title: "Lý do", dataIndex: "reason", key: "reason", render: (v) => v || "—" },
  ];

  return (
    <Card
      title="Lịch sử reset mật khẩu"
      extra={
        <Button icon={<DownloadOutlined />} onClick={exportCsv}>
          Xuất CSV (trang hiện tại)
        </Button>
      }
    >
      <Space style={{ marginBottom: 16 }} wrap>
        <Input
          placeholder="Lọc theo username"
          prefix={<SearchOutlined />}
          allowClear
          value={username}
          onChange={(e) => setUsername(e.target.value)}
          onPressEnter={onSearch}
          style={{ width: 220 }}
        />
        <DatePicker
          placeholder="Lọc theo ngày"
          onChange={(d) => setDate(d ? d.format("YYYY-MM-DD") : "")}
        />
        <Button type="primary" onClick={onSearch}>
          Lọc
        </Button>
      </Space>
      <Table
        rowKey="uuid"
        loading={loading}
        columns={columns}
        dataSource={logs}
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
        scroll={{ x: 700 }}
      />
    </Card>
  );
}
