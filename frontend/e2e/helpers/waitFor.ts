/**
 :: Customized waiting function
 * Provides a universal waiting logic for handling asynchronous operations and UI updates.
 */

import { Page } from '@playwright/test';

/**
 :: Waiting for conditions to be established
 * @param condition - Conditional function, stop waiting when returning true
 * @param options - Configuration Options
 */
export async function waitForCondition(
  condition: () => Promise<boolean>,
  options: {
    timeout?: number;
    interval?: number;
    errorMessage?: string;
  } = {}
): Promise<void> {
  const { timeout = 30000, interval = 500, errorMessage = 'Timed out waiting for the condition.' } = options;

  const startTime = Date.now();

  while (Date.now() - startTime < timeout) {
    if (await condition()) {
      return;
    }
    await new Promise(resolve => setTimeout(resolve, interval));
  }

  throw new Error(errorMessage);
}

/**
 :: Waiting for elements to emerge and stabilize
 :: Wait until elements appear and wait a little longer to ensure that they do not disappear immediately
 */
export async function waitForElementStable(
  page: Page,
  selector: string,
  options: {
    timeout?: number;
    stabilityDuration?: number;
  } = {}
): Promise<void> {
  const { timeout = 30000, stabilityDuration = 500 } = options;

  // Waiting for elements to appear
  await page.waitForSelector(selector, { timeout, state: 'visible' });

  // Waiting for stabilization period
  await new Promise(resolve => setTimeout(resolve, stabilityDuration));

  // Confirm again that the elements are still visible.
  const isVisible = await page.isVisible(selector);
  if (!isVisible) {
    throw new Error(`Element ${selector} disappeared while waiting for it to stabilize.`);
  }
}

/**
 * Waiting for the end of loating status
 :: Waiting for the disappearance of a specific loating indicator
 */
export async function waitForLoadingComplete(
  page: Page,
  loadingSelector: string = '[data-testid="loading"]',
  options: {
    timeout?: number;
  } = {}
): Promise<void> {
  const { timeout = 90000 } = options;

  try {
    // If elements exist, wait for them to disappear
    await page.waitForSelector(loadingSelector, {
      state: 'hidden',
      timeout,
    });
  } catch (error) {
    // If the elements don't exist, go straight back.
    const exists = await page.locator(loadingSelector).count();
    if (exists === 0) {
      return;
    }
    throw error;
  }
}

/**
 :: Pending completion of network requests
 * Waiting for the response to specific URL requests.
 */
export async function waitForApiResponse(
  page: Page,
  urlPattern: string | RegExp,
  options: {
    timeout?: number;
    method?: string;
  } = {}
): Promise<any> {
  const { timeout = 60000, method } = options;

  const response = await page.waitForResponse(
    resp => {
      const url = resp.url();
      const matchesUrl =
        typeof urlPattern === 'string'
          ? url.includes(urlPattern)
          : urlPattern.test(url);

      const matchesMethod = method ? resp.request().method() === method : true;

      return matchesUrl && matchesMethod;
    },
    { timeout }
  );

  return response.json();
}

/**
 :: Pending completion of multiple network requests
 * Used to wait for a series of API calls.
 */
export async function waitForMultipleApiResponses(
  page: Page,
  urlPatterns: Array<string | RegExp>,
  options: {
    timeout?: number;
  } = {}
): Promise<any[]> {
  const { timeout = 60000 } = options;

  const promises = urlPatterns.map(pattern =>
    waitForApiResponse(page, pattern, { timeout })
  );

  return Promise.all(promises);
}

/**
 * Relocate waiting function
 * Execute the check function at a fixed interval until return true or timeout
 */
export async function poll<T>(
  fn: () => Promise<T>,
  predicate: (result: T) => boolean,
  options: {
    timeout?: number;
    interval?: number;
    errorMessage?: string;
  } = {}
): Promise<T> {
  const { timeout = 30000, interval = 1000, errorMessage = 'Polling timed out.' } = options;

  const startTime = Date.now();

  while (Date.now() - startTime < timeout) {
    const result = await fn();
    if (predicate(result)) {
      return result;
    }
    await new Promise(resolve => setTimeout(resolve, interval));
  }

  throw new Error(errorMessage);
}

/**
 :: Pending text updates
 * Waiting for elements whose text content matches a particular value or regular expression
 */
export async function waitForTextContent(
  page: Page,
  selector: string,
  expectedText: string | RegExp,
  options: {
    timeout?: number;
  } = {}
): Promise<void> {
  const { timeout = 30000 } = options;

  await waitForCondition(
    async () => {
      const element = page.locator(selector);
      const count = await element.count();
      if (count === 0) return false;

      const text = await element.textContent();
      if (!text) return false;

      if (typeof expectedText === 'string') {
        return text.includes(expectedText);
      } else {
        return expectedText.test(text);
      }
    },
    {
      timeout,
      errorMessage: `Timed out waiting for ${selector} to contain ${expectedText}.`,
    }
  );
}
