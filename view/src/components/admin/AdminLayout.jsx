import { useState, useEffect } from "react";
import { Layout, Menu, Button, Typography, Grid } from "antd";
import {
  DashboardOutlined,
  TeamOutlined,
  FileTextOutlined,
  AuditOutlined,
  SettingOutlined,
  LogoutOutlined,
  MenuOutlined,
} from "@ant-design/icons";
import { Outlet, useNavigate, useLocation } from "react-router-dom";
import { useSelector, useDispatch } from "react-redux";
import { api } from "../../utils/api";
import { clearAuth } from "../../store/authSlice";
import "../../styles/admin.css";

const { Header, Sider, Content } = Layout;
const { useBreakpoint } = Grid;

const ITEMS = [
  { key: "/admin/dashboard", icon: <DashboardOutlined />, label: "Tổng quan" },
  { key: "/admin/users", icon: <TeamOutlined />, label: "Người dùng" },
  { key: "/admin/logs", icon: <FileTextOutlined />, label: "Lịch sử" },
  { key: "/admin/audit", icon: <AuditOutlined />, label: "Nhật ký hệ thống" },
  { key: "/admin/settings", icon: <SettingOutlined />, label: "Cài đặt" },
];

export default function AdminLayout() {
  const navigate = useNavigate();
  const location = useLocation();
  const dispatch = useDispatch();
  const user = useSelector((s) => s.auth.user);
  const screens = useBreakpoint();
  const [collapsed, setCollapsed] = useState(false);

  useEffect(() => {
    document.title = "CNTT - Quản Trị Hệ Thống";
  }, []);

  const logout = async () => {
    await api.post("/api/admin/logout", {});
    dispatch(clearAuth());
    navigate("/admin/login", { replace: true });
  };

  return (
    <Layout style={{ height: "100vh", overflow: "hidden" }}>
      <Sider
        breakpoint="lg"
        collapsedWidth={screens.xs ? 0 : 80}
        collapsible
        collapsed={collapsed}
        onCollapse={setCollapsed}
        theme="dark"
      >
        <div
          style={{
            height: 56,
            display: "flex",
            alignItems: "center",
            gap: 8,
            padding: "0 16px",
            color: "#fff",
            fontWeight: 700,
          }}
        >
          <img src="/images/logo-white.png" alt="logo" style={{ height: 28 }} />
          {!collapsed && (
            <span style={{ fontSize: 13, lineHeight: 1.25 }}>
              CNTT - Quản Trị Hệ Thống
            </span>
          )}
        </div>
        <Menu
          theme="dark"
          mode="inline"
          selectedKeys={[location.pathname]}
          items={ITEMS}
          onClick={({ key }) => {
            navigate(key);
            if (screens.xs) setCollapsed(true); // đóng menu sau khi chọn trên mobile
          }}
        />
      </Sider>
      <Layout>
        <Header
          style={{
            background: "#fff",
            padding: screens.xs ? "0 12px" : "0 20px",
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 12,
            boxShadow: "0 1px 4px rgba(0,0,0,0.08)",
          }}
        >
          <Button
            type="text"
            icon={<MenuOutlined />}
            onClick={() => setCollapsed((c) => !c)}
            aria-label="Menu"
          />
          <div
            style={{
              display: "flex",
              alignItems: "center",
              gap: 12,
              minWidth: 0,
            }}
          >
            <Typography.Text
              strong
              ellipsis
              style={{ maxWidth: screens.xs ? 110 : 240 }}
            >
              {user?.display_name || user?.username}
            </Typography.Text>
            <Button icon={<LogoutOutlined />} onClick={logout}>
              {screens.xs ? "" : "Đăng xuất"}
            </Button>
          </div>
        </Header>
        <Content
          style={{
            margin: 8,
            overflow: "auto",
            display: "flex",
            flexDirection: "column",
            minHeight: 0,
          }}
        >
          <Outlet />
        </Content>
      </Layout>
    </Layout>
  );
}
