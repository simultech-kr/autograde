import { Fragment, type ComponentPropsWithoutRef } from "react";
import styles from "./portal-location.module.css";

type Destination = {href: string; label: string; onFollow?: () => void};

export function PortalLink({onFollow, ...props}: Omit<ComponentPropsWithoutRef<"a">, "onClick"> & {onFollow?: () => void}) {
  return <a {...props} onClick={event => {
    if (!onFollow || event.defaultPrevented || event.button !== 0 ||
        event.metaKey || event.ctrlKey || event.altKey || event.shiftKey) return;
    event.preventDefault();
    onFollow();
  }} />;
}

export function PortalLocation({ancestors, current, backLabel, compactOnMobile, contextLabel}: {
  ancestors: Destination[]; current: string; backLabel: string; compactOnMobile?: boolean; contextLabel?: string;
}) {
  const parent = ancestors[ancestors.length - 1];
  return <div className={styles.locationRow} data-compact={compactOnMobile || undefined}>
    {parent && <PortalLink className={styles.back} data-parent-link href={parent.href} onFollow={parent.onFollow}>
      <span aria-hidden="true">←</span> {backLabel}
    </PortalLink>}
    <nav className={styles.breadcrumb} aria-label="현재 위치">
      {ancestors.map(({href, label, onFollow}, index) => <Fragment key={href}>
        <PortalLink href={href} onFollow={onFollow} className={compactOnMobile && index > 0 ? styles.context : undefined}
          title={compactOnMobile && index > 0 ? label : undefined}>{label}</PortalLink><span aria-hidden="true">/</span>
      </Fragment>)}
      {contextLabel && <><span className={styles.context} title={contextLabel}>{contextLabel}</span><span aria-hidden="true">/</span></>}
      <span aria-current="page">{current}</span>
    </nav>
  </div>;
}
