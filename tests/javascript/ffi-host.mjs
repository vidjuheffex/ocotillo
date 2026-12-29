export class Counter {
    constructor(value) { this.value = value; }
    add(value) { this.value += value; return this.value; }
}
export function invoke(callback, value) { return callback(value); }
export function fail() { throw Error("host failure"); }
export function same(a, b) { return a === b; }
export const object = { value: 40n };
