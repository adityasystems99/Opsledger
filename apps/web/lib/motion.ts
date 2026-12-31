// When scroll-driven motion is allowed. Outside these queries sections stack normally.

const NO_PREFERENCE = "(prefers-reduced-motion: no-preference)";

export const MOTION_QUERY = NO_PREFERENCE;
export const CURTAIN_QUERY = `(min-width: 768px) and ${NO_PREFERENCE}`;
/** The pinned horizontal rail needs more room than the wipe. */
export const RAIL_QUERY = `(min-width: 1024px) and ${NO_PREFERENCE}`;
