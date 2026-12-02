declare module "delatin" {
  export default class Delatin {
    constructor(data: ArrayLike<number>, width: number, height?: number);
    coords: number[];
    triangles: number[];
    run(maxError?: number): void;
  }
}
