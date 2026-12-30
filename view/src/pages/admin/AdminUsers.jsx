import { useEffect, useMemo, useState } from "react";
import {
  Card, Table, Tag, Input, Select, Button, Space, Popconfirm, message, Tooltip,
} from "antd";
import { ReloadOutlined, MailOutlined, SearchOutlined } from "@ant-design/icons";
import dayjs from "dayjs";
import { useDispatch, useSelector } from "react-redux";
import { api } from "../../utils/api";
import { setUsers } from "../../store/adminSlice";
import { statusLabel } from "../../utils/passwordExpiry";
import { useTableScrollY } from "../../utils/useTableScrollY";

export default function AdminUsers() {
  const dispatch = useDispatch();
  const users = useSelector((s) => s.admin.users);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState("all");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [tableRef, scrollY] = useTableScrollY();

  const load = async () => {
    setLoading(true);
    const { ok, data } = await api.get("/api/admin/users");
    if (ok && data.success) dispatch(setUsers(data));
    else message.error("Không tải được danh sách user");
    setLoading(false);
  };

  useEffect(() => {
    load();
  }, []); // eslint-disable-line

  // Đổi tìm kiếm / bộ lọc → quay về trang 1
  useEffect(() => {
    setPage(1);
  }, [search, filter]);

  const refreshCache = async () => {
    setRefreshing(true);
    const { ok, data } = await api.post("/api/admin/refresh-cache", {});
    if (ok && data.success) {
      message.success(`Đã đồng bộ ${data.synced} user từ AD`);
      await load();
    } else {
      message.error(data.message || "Sync thất bại");
    }
    setRefreshing(false);
  };

  const sendLink = async (uuid) => {
    // Gửi uuid bí danh (không gửi username); server tự resolve → query AD
    const { ok, data } = await api.post("/api/admin/send-reset-link", { uuid });
    if (ok && data.success) message.success(data.message);
    else message.error(data.message || "Gửi thất bại");
  };

  const filtered = useMemo(() => {
    let rows = users;
    const q = search.trim().toLowerCase();
    if (q) {
      rows = rows.filter(
        (u) =>
          u.username.toLowerCase().includes(q) ||
          (u.display_name || "").toLowerCase().includes(q),
      );
    }
    if (filter === "expiring")
      rows = rows.filter((u) => u.status === "active" && u.days_left != null && u.days_left >= 0 && u.days_left <= 14);
    else if (filter === "expired")
      rows = rows.filter((u) => u.status === "active" && u.days_left != null && u.days_left < 0);
    else if (filter === "never")
      rows = rows.filter((u) => u.status === "never");
    else if (filter === "must_change")
      rows = rows.filter((u) => u.status === "must_change");
    return rows;
  }, [users, search, filter]);

  const columns = [
    { title: "Tên đăng nhập", dataIndex: "username", key: "username", sorter: (a, b) => a.username.localeCompare(b.username) },
    { title: "Họ tên", dataIndex: "display_name", key: "display_name" },
    { title: "Email", dataIndex: "mail", key: "mail", render: (v) => v || <Tag>—</Tag> },
    {
      title: "Trạng thái",
      key: "status",
      render: (_, r) => {
        if (r.disabled) return <Tag color="red">Đã khóa</Tag>;
        const s = statusLabel(r.status, r.days_left);
        return <Tag color={s.color}>{s.text}</Tag>;
      },
    },
    { title: "Ngày hết hạn", dataIndex: "expiry_date", key: "expiry_date",
      render: (v) => (v ? dayjs(v).format("DD-MM-YYYY") : "—") },
    {
      title: "Hành động",
      key: "action",
      render: (_, r) => (
        <Popconfirm
          title="Gửi link đổi mật khẩu?"
          description={r.mail ? `Gửi đến ${r.mail}` : "Tài khoản chưa có email"}
          onConfirm={() => sendLink(r.uuid)}
          okText="Gửi"
          cancelText="Hủy"
          disabled={!r.mail}
        >
          <Tooltip title={!r.mail ? "Chưa có email" : ""}>
            <Button size="small" icon={<MailOutlined />} disabled={!r.mail}>
              Gửi link đổi MK
            </Button>
          </Tooltip>
        </Popconfirm>
      ),
    },
  ];

  return (
    <Card
      title="Người dùng Active Directory"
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
        <Button icon={<ReloadOutlined />} loading={refreshing} onClick={refreshCache}>
          Làm mới cache
        </Button>
      }
    >
      <Space style={{ margin: "12px 12px 16px" }} wrap>
        <Input
          placeholder="Tìm username / họ tên"
          prefix={<SearchOutlined />}
          allowClear
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          style={{ width: 240 }}
        />
        <Select
          value={filter}
          onChange={setFilter}
          style={{ width: 200 }}
          options={[
            { value: "all", label: "Tất cả" },
            { value: "expiring", label: "Sắp hết hạn (≤14 ngày)" },
            { value: "expired", label: "Đã hết hạn" },
            { value: "never", label: "Không hết hạn" },
            { value: "must_change", label: "Phải đổi lần đầu" },
          ]}
        />
      </Space>
      <div ref={tableRef} style={{ flex: 1, minHeight: 0, padding: "0 12px 12px" }}>
        <Table
          rowKey="uuid"
          loading={loading}
          columns={columns}
          dataSource={filtered}
          size="small"
          pagination={{
            current: page,
            pageSize,
            showSizeChanger: true,
            pageSizeOptions: [20, 50, 100, 200],
            showTotal: (t) => `${t} user`,
            onChange: (p, ps) => {
              setPage(ps !== pageSize ? 1 : p); // đổi pageSize → về trang 1
              setPageSize(ps);
            },
          }}
          scroll={{ x: 800, y: scrollY }}
        />
      </div>
    </Card>
  );
}
