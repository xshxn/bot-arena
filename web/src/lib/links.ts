/** Where to find the person behind this. A link without an address isn't shown. */
const ALL = [
  { name: "GitHub", href: "https://github.com/xshxn" },
  { name: "LinkedIn", href: "" }, // the address of your profile, https://www.linkedin.com/in/...
];

export const LINKS = ALL.filter((link) => link.href);
