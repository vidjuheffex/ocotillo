export function delayed(value, ms = 10) {
    return new Promise(resolve => setTimeout(() => resolve(value), ms));
}
export function rejectLater(message) {
    return new Promise((_, reject) => setTimeout(() => reject(new Error(message)), 1));
}
export async function invokeAsync(fn, value) {
    return await fn(value);
}
export function thenable(value) {
    return { then(resolve) { resolve(value); resolve(0); } };
}
