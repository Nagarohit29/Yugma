import { notFound } from "next/navigation";
import Access from "./screen";
export default async function Page({
  params,
}: Readonly<{
  params: Promise<{ access: string }>;
}>) {
  const { access } = await params;
  if (!["signup", "login", "reset", "forgot"].includes(access)) notFound();
  return <Access mode={access} />;
}
