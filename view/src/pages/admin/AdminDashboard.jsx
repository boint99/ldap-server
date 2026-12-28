import { useEffect, useState } from "react";
import { Row, Col, Card, Statistic, Skeleton, message } from "antd";
import {
  CheckCircleOutlined,
  CloseCircleOutlined,
  TeamOutlined,
  WarningOutlined,
  ClockCircleOutlined,
  CalendarOutlined,
} from "@ant-design/icons";
import { useDispatch, useSelector } from "react-redux";
import { api } from "../../utils/api";
import { setStats } from "../../store/adminSlice";

export default function AdminDashboard() {
  const dispatch = useDispatch();
  const stats = useSelector((s) => s.admin.stats);
  const [loading, setLoading] = useState(!stats);

  useEffect(() => {
    (async () => {
      setLoading(true);
      const { ok, data } = await api.get("/api/admin/dashboard");
      if (ok && data.success) dispatch(setStats(data));
      else message.error("Không tải được thống kê");
      setLoading(false);
    })();
  }, [dispatch]);

  if (loading) {
    return (
      <div style={{ padding: "0 8px" }}>
        <Row gutter={[16, 16]}>
          {Array.from({ length: 6 }).map((_, i) => (
            <Col xs={24} sm={12} lg={8} key={i}>
              <Card>
                <Skeleton active paragraph={{ rows: 1 }} />
              </Card>
            </Col>
          ))}
        </Row>
      </div>
    );
  }

  const tiles = [
    { title: "Reset hôm nay", value: stats?.resets_today, icon: <CheckCircleOutlined />, color: "#057a55" },
    { title: "Reset 7 ngày", value: stats?.resets_week, icon: <CalendarOutlined />, color: "#1a56db" },
    { title: "Thất bại hôm nay", value: stats?.fails_today, icon: <CloseCircleOutlined />, color: "#e02424" },
    { title: "Tổng user (cache)", value: stats?.total_users, icon: <TeamOutlined />, color: "#111928" },
    { title: "Sắp hết hạn (≤14 ngày)", value: stats?.expiring_soon, icon: <WarningOutlined />, color: "#c27803" },
    { title: "Đã hết hạn", value: stats?.expired, icon: <ClockCircleOutlined />, color: "#e02424" },
  ];

  return (
    <div style={{ padding: "0 8px" }}>
      <Row gutter={[16, 16]}>
        {tiles.map((t) => (
          <Col xs={24} sm={12} lg={8} key={t.title}>
            <Card>
              <Statistic
                title={t.title}
                value={t.value ?? 0}
                prefix={<span style={{ color: t.color }}>{t.icon}</span>}
                valueStyle={{ color: t.color }}
              />
            </Card>
          </Col>
        ))}
      </Row>
    </div>
  );
}
