const rawPort = process.env.YIDA_PHASE2_API_PORT ?? '8005'
const port = Number(rawPort)

if (!/^\d+$/.test(rawPort) || !Number.isInteger(port) || port < 1024 || port > 65535 || port === 8002) {
  throw new Error('YIDA_PHASE2_API_PORT must be an isolated local port other than 8002.')
}

export default {
  preview: {
    host: '127.0.0.1',
    port: 4180,
    strictPort: true,
    proxy: {
      '/api/v1': { target: `http://127.0.0.1:${port}`, changeOrigin: true },
    },
  },
}
