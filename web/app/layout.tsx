import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "MuseRadio · AI 音乐电台",
  description: "用自然语言创建会随反馈变化的个性化音乐电台。",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="zh-CN">
      <body>{children}</body>
    </html>
  );
}
