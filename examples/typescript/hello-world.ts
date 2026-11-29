// Hello World in TypeScript
// Author: RupeshMaster
// Description: A simple program that prints "Hello, World!" to the console

/**
 * Builds the lines of the greeting message
 */
function greeting(): string[] {
    return ["Hello, World!", "Welcome to Open Source Playground! 🎮"];
}

/**
 * Main function that prints the greeting message
 */
function main(): void {
    for (const line of greeting()) {
        console.log(line);
    }
}

// Call the main function
main();
