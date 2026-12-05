const express = require('express');
const os = require('os');
const app = express();

app.get('/orders', (req, res) => {
  res.json({ service: 'orders-api', replica_host: os.hostname(), status: 'ok' });
});

app.get('/health', (req, res) => {
  res.status(200).send('OK');
});

app.listen(3000, '0.0.0.0', () => console.log('Orders API listening on 3000'));
