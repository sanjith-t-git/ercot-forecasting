// The built site is committed to docs/explore, which GitHub Pages already serves next to the scorecard.
export default {
  base: "./",
  build: { outDir: "../docs/explore", emptyOutDir: true, chunkSizeWarningLimit: 800 },
};
