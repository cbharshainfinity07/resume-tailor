import { useEffect, useRef, useState } from "react";

/** Resume pages floating in 3D, drawn at low resolution and dithered to paper, ink and one marker colour. */
const FRAGMENT = `
precision highp float;
uniform vec2 uR, uM, uC; uniform float uT, uS, uZ;
const vec3 INK = vec3(.067,.075,.059), PAPER = vec3(.992,.988,.965), MARK = vec3(1.,.31,.122);

float bayer2(vec2 a){ a = floor(a); return fract(a.x / 2. + a.y * a.y * .75); }
float bayer(vec2 a){ return bayer2(.25*a)*.0625 + bayer2(.5*a)*.25 + bayer2(a) + .0078; }
float hash(float n){ return fract(sin(n * 91.7) * 4375.85); }
mat3 turn(vec3 a){
  vec3 s = sin(a), c = cos(a);
  return mat3(1.,0.,0., 0.,c.x,s.x, 0.,-s.x,c.x) * mat3(c.y,0.,-s.y, 0.,1.,0., s.y,0.,c.y) * mat3(c.z,s.z,0., -s.z,c.z,0., 0.,0.,1.);
}
float bend(vec2 p, float i){ return .11*sin(p.x*2.1 + uT*.6 + i*1.7) + .08*sin(p.y*2.5 - uT*.45 + i*2.3); }

void place(float i, out vec3 pos, out mat3 m){
  vec3 a; float far = 1. + uS * .9;
  if (i < .5)       { pos = vec3( .00, .02,  .00); a = vec3(-.32, .42, -.13); }
  else if (i < 1.5) { pos = vec3( .92, .50, -.95); a = vec3( .28, -.38, .22); }
  else if (i < 2.5) { pos = vec3(-.98, -.42, -1.2); a = vec3(-.42, .52, .30); }
  else              { pos = vec3( .62, -.98, -1.7); a = vec3( .46, .20, -.42); }
  pos.xy *= far; pos.y += .04 * sin(uT*.5 + i*2.1) + uS * (.5 - .22*i);
  a += vec3(.05*sin(uT*.4 + i), .07*cos(uT*.33 + i*1.3), .03*sin(uT*.27 + i)) + vec3(-uM.y, uM.x, 0.) * (.28 - .05*i);
  a.x += uS * .7; a.z += uS * (.3 - .2*i);
  m = turn(a);
}
bool hit(vec3 ro, vec3 rd, float i, out float t, out vec2 q, out vec3 n, out float side){
  vec3 pos; mat3 m; place(i, pos, m);
  vec3 o = (ro - pos) * m, d = rd * m;
  t = -o.z / d.z;
  for (int k = 0; k < 4; k++) t = (bend(o.xy + d.xy*t, i) - o.z) / d.z;
  q = o.xy + d.xy * t; side = -sign(d.z);
  if (t < .01 || abs(q.x) > .72 || abs(q.y) > 1.) return false;
  float e = .02, h = bend(q, i);
  n = m * normalize(vec3(h - bend(q + vec2(e,0.), i), h - bend(q + vec2(0.,e), i), e)) * side;
  return true;
}
/* x: how much ink, y: marker */
vec2 print(vec2 q, float i){
  vec2 u = vec2(q.x/.72, -q.y)*.5 + .5;
  float r = floor(u.y*27.) - 2., f = fract(u.y*27.), x = u.x - .11;
  if (r < 0. || r > 22. || x < 0.) return vec2(0.);
  bool head = r==4. || r==9. || r==16. || r==21.;
  if (r==3. || r==8. || r==15. || r==20.) return vec2(0.);
  float w = r < 2. ? .42 : head ? .2 : .42 + .36*hash(r + i*7.);
  float inset = (r > 4. && !head) ? .035 : 0.;
  float on = step(inset, x) * step(x, w) * (r < 2. ? 1. : head ? step(.12, f)*step(f, .8) : step(.3, f)*step(f, .68));
  float mark = 0.;
  if (i < .5 && (r==6. || r==11. || r==13. || r==18.)) {
    float go = clamp(fract(uT*.07 - r*.028)*3.2, 0., 1.);
    mark = step(inset - .015, x) * step(x, mix(-.1, w + .02, go)) * step(.05, f) * step(f, .95);
  }
  return vec2(on, mark);
}
void main(){
  vec2 p = (gl_FragCoord.xy*2. - uR) / uR.y - uC;
  vec3 ro = vec3(0., 0., uZ), rd = normalize(vec3(p, -2.3)), light = normalize(vec3(-.55, .75, .62));
  float cut = bayer(gl_FragCoord.xy), best = 1e5, who = -1., t, side, bs = 1.; vec2 q, bq; vec3 n, bn;
  for (int j = 0; j < 4; j++) if (hit(ro, rd, float(j), t, q, n, side) && t < best) { best = t; who = float(j); bq = q; bn = n; bs = side; }
  vec3 at = who < 0. ? ro + rd * ((-2.7 - ro.z) / rd.z) : ro + rd*best + bn*.03;
  float shade = 1.;
  for (int j = 0; j < 4; j++) if (float(j) != who && hit(at, light, float(j), t, q, n, side)) shade = who < 0. ? .62 : .5;
  if (who < 0.) { float s = step(shade, cut) * step(shade, .9); gl_FragColor = vec4(INK*s, s); return; }
  float lum = (.34 + .74*max(dot(bn, light), 0.)) * shade;
  vec2 ink = bs > 0. ? print(bq, who) : vec2(0.);
  vec3 c = mix(INK, ink.y > .5 ? MARK : PAPER, step(cut, lum));
  if (ink.x > .5) c = mix(INK, PAPER, step(cut, lum*.13));
  gl_FragColor = vec4(c, 1.);
}`;
const VERTEX = "attribute vec2 a; void main(){ gl_Position = vec4(a, 0., 1.); }";
const DOT = 2.5; // size of one dither dot in CSS pixels

export function Sheets({ className = "", centre = [0.64, 0.08], still = false }: { className?: string; centre?: [number, number]; still?: boolean }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const [failed, setFailed] = useState(false);
  const [cx, cy] = centre;

  useEffect(() => {
    const canvas = ref.current!;
    const gl = canvas.getContext("webgl", { alpha: true, antialias: false, powerPreference: "low-power" });
    if (!gl) return setFailed(true);
    const program = gl.createProgram()!;
    for (const [type, code] of [[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, FRAGMENT]] as const) {
      const s = gl.createShader(type)!;
      gl.shaderSource(s, code);
      gl.compileShader(s);
      if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) console.error(gl.getShaderInfoLog(s));
      gl.attachShader(program, s);
    }
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return setFailed(true);
    gl.useProgram(program);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0);
    gl.bindAttribLocation(program, 0, "a");
    gl.vertexAttribPointer(gl.getAttribLocation(program, "a"), 2, gl.FLOAT, false, 0, 0);
    const u = Object.fromEntries(["uR", "uM", "uC", "uT", "uS", "uZ"].map((n) => [n, gl.getUniformLocation(program, n)]));

    const calm = matchMedia("(prefers-reduced-motion: reduce)");
    const mouse = { x: 0, y: 0, tx: 0, ty: 0 };
    let frame = 0, visible = true, clock = 9, last = 0;

    const draw = () => {
      const box = canvas.getBoundingClientRect();
      const narrow = box.width < 800;
      gl.uniform2f(u.uR, canvas.width, canvas.height);
      gl.uniform2f(u.uM, mouse.x, mouse.y);
      gl.uniform2f(u.uC, narrow ? 0 : cx * (box.width / box.height), narrow ? -0.42 : cy);
      gl.uniform1f(u.uT, clock);
      gl.uniform1f(u.uS, still || calm.matches ? 0 : Math.min(Math.max(-box.top / box.height, 0), 1));
      gl.uniform1f(u.uZ, narrow ? 6.2 : 4.3);
      gl.drawArrays(gl.TRIANGLES, 0, 3);
    };
    const loop = (now: number) => {
      clock += Math.min((now - last) / 1000, 0.05);
      last = now;
      mouse.x += (mouse.tx - mouse.x) * 0.06;
      mouse.y += (mouse.ty - mouse.y) * 0.06;
      draw();
      frame = requestAnimationFrame(loop);
    };
    const restart = () => {
      cancelAnimationFrame(frame);
      last = performance.now();
      if (!visible || document.hidden) return;
      if (calm.matches) draw();
      else frame = requestAnimationFrame(loop);
    };
    const size = new ResizeObserver(() => {
      canvas.width = Math.max(1, Math.round(canvas.clientWidth / DOT));
      canvas.height = Math.max(1, Math.round(canvas.clientHeight / DOT));
      gl.viewport(0, 0, canvas.width, canvas.height);
      draw();
    });
    const seen = new IntersectionObserver(([e]) => { visible = e.isIntersecting; restart(); });
    const move = (e: PointerEvent) => {
      if (e.pointerType !== "mouse") return;
      mouse.tx = (e.clientX / innerWidth) * 2 - 1;
      mouse.ty = 1 - (e.clientY / innerHeight) * 2;
    };
    size.observe(canvas);
    seen.observe(canvas);
    addEventListener("pointermove", move, { passive: true });
    document.addEventListener("visibilitychange", restart);
    calm.addEventListener("change", restart);
    return () => {
      cancelAnimationFrame(frame);
      size.disconnect();
      seen.disconnect();
      removeEventListener("pointermove", move);
      document.removeEventListener("visibilitychange", restart);
      calm.removeEventListener("change", restart);
    };
  }, [cx, cy, still]);

  return failed ? null : <canvas ref={ref} className={`sheets ${className}`} aria-hidden="true" />;
}
