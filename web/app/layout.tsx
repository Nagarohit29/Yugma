import "@fontsource-variable/inter";
import "@fontsource-variable/space-grotesk";
import "@fontsource-variable/jetbrains-mono";
import "./style.css";
export const dynamic = "force-dynamic";
export const metadata = {
  title: "Yugma · Verified business analytics",
  description: "Explore Olist data with SQL and Pandas side by side.",
};
export default function Layout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
