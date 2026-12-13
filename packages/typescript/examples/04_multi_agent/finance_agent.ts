/**
 * Finance Agent - Part of multi-agent example.
 *
 * Run: npx tsx examples/04_multi_agent/finance_agent.ts
 */
import { z } from 'zod';
import { Agent } from '../../src/index.js';

const stockPrices: Record<string, number> = { AAPL: 178.5, GOOGL: 141.25, MSFT: 378.9, AMZN: 178.25, TSLA: 248.5 };

const agent = new Agent({ name: 'FinanceAgent', description: 'Financial data and analysis' });

agent.skill('get_stock_price', { description: 'Get stock price', tags: ['finance'] }, async (params) => {
  const symbol = z.string().parse(params.symbol);
  const price = stockPrices[symbol.toUpperCase()];
  if (!price) return { error: 'Unknown symbol: ' + symbol };
  return { symbol: symbol.toUpperCase(), price, currency: 'USD' };
});

agent.skill('get_portfolio_value', { description: 'Calculate portfolio value', tags: ['finance'] }, async (params) => {
  const holdings = z.record(z.string(), z.number()).parse(params.holdings);
  let total = 0;
  const details: Array<{ symbol: string; shares: number; price: number; value: number }> = [];
  for (const [symbol, shares] of Object.entries(holdings)) {
    const price = stockPrices[symbol.toUpperCase()] || 0;
    const value = price * shares;
    total += value;
    details.push({ symbol: symbol.toUpperCase(), shares, price, value });
  }
  return { total_value: total, currency: 'USD', holdings: details };
});

await agent.run({ host: '127.0.0.1', port: 8788 });
