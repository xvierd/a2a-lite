/**
 * Multi-Agent Demo - Orchestrates multiple agents.
 *
 * First start: npx tsx examples/04_multi_agent/finance_agent.ts
 *              npx tsx examples/04_multi_agent/reporter_agent.ts
 * Then run:    npx tsx examples/04_multi_agent/run_demo.ts
 */
import { z } from 'zod';
import { AgentNetwork } from '../../src/index.js';

const network = new AgentNetwork();
network.add('finance', 'http://127.0.0.1:8788');
network.add('reporter', 'http://127.0.0.1:8789');

async function runDemo() {
  console.log('📊 Getting stock prices...');
  const holdings = { AAPL: 10, GOOGL: 5, MSFT: 8 };
  const stock = z.object({ price: z.number() });
  for (const symbol of Object.keys(holdings)) {
    const { price } = stock.parse(await network.call('finance', 'get_stock_price', { symbol }));
    console.log('   ' + symbol + ': $' + price);
  }

  console.log('💰 Calculating portfolio...');
  const portfolio = await network.call('finance', 'get_portfolio_value', { holdings });
  const { total_value } = z.object({ total_value: z.number() }).parse(portfolio);
  console.log('   Total: $' + total_value.toFixed(2));

  console.log('📝 Generating report...');
  const summary = await network.call('reporter', 'generate_summary', {
    data: { portfolio_value: total_value, stocks: Object.keys(holdings).length },
    format: 'markdown',
  });
  const { report } = z.object({ report: z.string() }).parse(summary);
  console.log(report);
}

runDemo().catch((error: unknown) => {
  console.error('Check that the finance and reporter agents are running.', error);
  process.exitCode = 1;
});
