/**
 :: Database support tool
 :: Provide clean-up and replacement functionality for testing databases
 *
 * Note: Current data cleanup is performed through API; it can be extended to direct database operations in the future.
 */

import { cleanupTestProjects, cleanupOldTestData } from './api';

/**
 :: Reset the test database
 :: Clean up all test-related data
 */
export async function resetTestDatabase(): Promise<{
  success: boolean;
  cleaned_projects: number;
}> {
  try {
    const cleanedCount = await cleanupTestProjects();

    return {
      success: true,
      cleaned_projects: cleanedCount,
    };
  } catch (error) {
    console.error('Failed to reset the test database:', error);
    return {
      success: false,
      cleaned_projects: 0,
    };
  }
}

/**
 :: Clean-up of older test data beyond the specified time
 * @param hours - Keep the latest N-hour data and remove earlier data
 */
export async function cleanupOldTests(hours: number = 24): Promise<number> {
  // Only 24 hours currently supported
  if (hours !== 24) {
    console.warn('Cleanup covers test data older than 24 hours.');
  }

  return cleanupOldTestData();
}

/**
 :: Validate whether the testing environment is clean
 :: Check for residual test data
 */
export async function verifyCleanEnvironment(): Promise<{
  is_clean: boolean;
  remaining_test_projects: number;
}> {
  try {
    // Try to clean up and test the residue data.
    const remainingCount = await cleanupTestProjects();

    return {
      is_clean: remainingCount === 0,
      remaining_test_projects: remainingCount,
    };
  } catch (error) {
    console.error('Environment check failed:', error);
    return {
      is_clean: false,
      remaining_test_projects: -1,
    };
  }
}

/**
 :: Prepare databases prior to testing
 :: Ensure that the testing environment is clean
 */
export async function beforeTestSetup(): Promise<void> {
  // Clear old test data
  await cleanupOldTestData();

  // Optional: Validation environment
  const { is_clean, remaining_test_projects } = await verifyCleanEnvironment();

  if (!is_clean && remaining_test_projects > 5) {
    console.warn(
      `Warning: ${remaining_test_projects} test projects remain and may slow down the tests.`
    );
  }
}

/**
 :: Clean-up of databases after testing
 * Delete all data created by testing
 */
export async function afterTestCleanup(options: {
  keepFailedTestData?: boolean;
  testPassed?: boolean;
} = {}): Promise<void> {
  const { keepFailedTestData = true, testPassed = true } = options;

  // Skip cleaning if test failed and configured to save failed data
  if (!testPassed && keepFailedTestData) {
    console.log('The test failed. Keeping its data for debugging.');
    return;
  }

  // Clean-up of test items
  const cleanedCount = await cleanupTestProjects();

  if (cleanedCount > 0) {
    console.log(`Removed ${cleanedCount} test projects.`);
  }
}

// ============================================================================
// Future expansion: direct database operation (needs configuration of database connection)
// ============================================================================

/**
 * Directly execute the SQL query (reserved interface)
 :: Need to configure database connections for use
 */
export async function executeSQL(query: string): Promise<any> {
  throw new Error('Use the API to clean up test data.');
}

/**
 :: Backup test data (preset interfaces)
 */
export async function backupDatabase(): Promise<string> {
  throw new Error('Database backup is unavailable.');
}

/**
 :: Recovery of test data (preserve interfaces)
 */
export async function restoreDatabase(backupPath: string): Promise<void> {
  throw new Error('Database restore is unavailable.');
}
