"use client";

import { ClipboardList, FilePlus2 } from "lucide-react";
import Image from "next/image";
import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";

const navigation = [
  { label: "Espace client", href: "/", icon: FilePlus2 },
  { label: "Espace agent", href: "/agent", icon: ClipboardList },
];

export function Shell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  return (
    <div className="shell">
      <header className="masthead"><div className="masthead-inner">
        <Link className="brand" href="/" aria-label="Accueil VeriClaim">
          <Image src="/axa.svg" width={48} height={48} alt="AXA" />
          <span>VeriClaim <small>Prototype</small></span>
        </Link>
        <nav aria-label="Portails" className="navigation">
          {navigation.map(({ label, href, icon: Icon }) => (
            <Link key={href} href={href} aria-current={pathname === href ? "page" : undefined}>
              <Icon size={19} />{label}
            </Link>
          ))}
        </nav>
      </div></header>
      <main id="main-content" className="workspace">{children}</main>
    </div>
  );
}
