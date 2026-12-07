// Extrai os objetos DADOS e LAI do HTML original e grava como JSON (baseline de fallback).
const fs = require('fs');
const html = fs.readFileSync(__dirname + '/ouvidoria_original.html', 'utf8');
const d = html.match(/const DADOS = (\{[\s\S]*?\n  \});\n  const UF_NOME/)[1];
const l = html.match(/const LAI = (\{[\s\S]*?\});\n  const LAI_ANOS/)[1];
const DADOS = eval('(' + d + ')'), LAI = eval('(' + l + ')');
fs.writeFileSync(__dirname + '/../data/baseline_ouvidoria.json', JSON.stringify(DADOS, null, 1));
fs.writeFileSync(__dirname + '/../data/baseline_lai.json', JSON.stringify(LAI, null, 1));
console.log(Object.keys(DADOS), Object.keys(LAI));
