export class Counter {
    constructor(value) { this.value = value; }
    add(value) { this.value += value; return this.value; }
}
export function invoke(callback, value) { return callback(value); }
export function fail() { throw Error("host failure"); }
export function same(a, b) { return a === b; }
export const object = { value: 40n };

export const ordering = {
    value: 0,
    get method() {
        this.value += 1;
        return function (arg) { return 40 + arg; };
    },
    get argument() { return this.value === 1 ? 2 : 0; }
};
