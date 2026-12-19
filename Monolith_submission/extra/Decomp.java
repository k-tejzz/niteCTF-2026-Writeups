import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.*;
import ghidra.program.model.listing.*;
public class Decomp extends GhidraScript {
  public void run() throws Exception {
    DecompInterface d=new DecompInterface(); d.openProgram(currentProgram);
    for (Function f: currentProgram.getFunctionManager().getFunctions(true)) {
      DecompileResults r=d.decompileFunction(f,120,monitor);
      if(r.getDecompiledFunction()!=null) println("//==== "+f.getName()+" @"+f.getEntryPoint()+"\n"+r.getDecompiledFunction().getC());
    }
  }
}
