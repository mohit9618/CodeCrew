import "./globals.css";

export const metadata = {
  title: "CodeCrew",
  description: "Multi-agent AI software team",
};

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}