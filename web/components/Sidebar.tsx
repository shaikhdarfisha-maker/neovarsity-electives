"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";
import { NAV } from "@/lib/nav";
import { NAV_ICONS, MenuIcon, SignOutIcon } from "@/components/Icons";

export default function Sidebar({
  userEmail,
  reviewCount,
}: {
  userEmail: string;
  reviewCount: number;
}) {
  const pathname = usePathname();
  const [open, setOpen] = useState(false);

  const nav = (
    <nav className="flex-1 space-y-0.5 px-2 py-2">
      {NAV.map((item) => {
        const Icon = NAV_ICONS[item.key];
        const active =
          pathname === item.href || pathname.startsWith(item.href + "/");
        return (
          <Link
            key={item.key}
            href={item.href}
            onClick={() => setOpen(false)}
            aria-current={active ? "page" : undefined}
            className={[
              "flex items-center gap-3 rounded-md px-3 py-2 text-[13.5px]",
              active
                ? "bg-sidebar-active text-white"
                : "text-sidebar-text hover:bg-sidebar-active/60 hover:text-white",
            ].join(" ")}
          >
            {Icon ? <Icon className="shrink-0 opacity-90" /> : null}
            <span className="flex-1">{item.label}</span>
            {item.badge === "review" && reviewCount > 0 ? (
              <span className="rounded-full bg-accent px-1.5 py-0.5 text-[11px] font-semibold text-white">
                {reviewCount}
              </span>
            ) : null}
          </Link>
        );
      })}
    </nav>
  );

  const brand = (
    <div className="flex items-center gap-2 px-4 py-4 text-white">
      <span className="grid h-7 w-7 place-items-center rounded-md bg-accent text-[13px] font-bold">
        N
      </span>
      <span className="text-[14px] font-semibold leading-tight">
        Neovarsity
        <span className="block text-[11px] font-normal text-sidebar-text">
          Electives admin
        </span>
      </span>
    </div>
  );

  const footer = (
    <div className="border-t border-white/10 px-3 py-3">
      <div className="truncate px-1 pb-2 text-[12px] text-sidebar-text" title={userEmail}>
        {userEmail || "—"}
      </div>
      <form action="/auth/signout" method="post">
        <button
          type="submit"
          className="flex w-full items-center gap-2 rounded-md px-2 py-2 text-[13px] text-sidebar-text hover:bg-sidebar-active hover:text-white"
        >
          <SignOutIcon aria-hidden /> Sign out
        </button>
      </form>
    </div>
  );

  return (
    <>
      {/* Mobile top bar */}
      <div className="flex items-center justify-between bg-sidebar px-4 py-3 lg:hidden">
        <div className="flex items-center gap-2 text-white">
          <span className="grid h-6 w-6 place-items-center rounded bg-accent text-[12px] font-bold">
            N
          </span>
          <span className="text-[13.5px] font-semibold">Electives admin</span>
        </div>
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          aria-label={open ? "Close menu" : "Open menu"}
          aria-expanded={open}
          className="rounded-md p-1.5 text-sidebar-text hover:bg-sidebar-active hover:text-white"
        >
          <MenuIcon />
        </button>
      </div>

      {/* Sidebar panel: always visible on lg, toggled on mobile */}
      <aside
        className={[
          "w-full flex-col bg-sidebar lg:flex lg:h-screen lg:w-60 lg:shrink-0 lg:sticky lg:top-0",
          open ? "flex" : "hidden",
        ].join(" ")}
      >
        {/* brand hidden on mobile (shown in top bar instead) */}
        <div className="hidden lg:block">{brand}</div>
        {nav}
        {footer}
      </aside>
    </>
  );
}
