// Preserve the published macOS invocation, including source-overlay testing.
if (process.platform !== 'darwin') throw new Error('Use check-package-screen-share.mjs for the Windows or WSLg package.');
await import('./check-package-screen-share.mjs');
