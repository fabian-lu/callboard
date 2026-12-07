# make        -> main.pdf (submission, plain Springer LNCS)
# make preprint -> main_preprint.pdf (arXiv: mascot in the title, links under the authors)
# make arxiv  -> arxiv_preprint.tar.gz (self-contained arXiv upload archive with main.bbl and \PREPRINT enabled)
all: main.pdf
preprint: main_preprint.pdf

main.pdf: main.tex references.bib
	pdflatex -halt-on-error -interaction=nonstopmode main.tex >/dev/null && bibtex main >/dev/null && \
	pdflatex -halt-on-error -interaction=nonstopmode main.tex >/dev/null && \
	pdflatex -halt-on-error -interaction=nonstopmode main.tex | grep -E "Output written|Error"

main_preprint.pdf: main.tex references.bib
	pdflatex -halt-on-error -interaction=nonstopmode -jobname=main_preprint "\def\PREPRINT{}\input{main.tex}" >/dev/null && bibtex main_preprint >/dev/null && \
	pdflatex -halt-on-error -interaction=nonstopmode -jobname=main_preprint "\def\PREPRINT{}\input{main.tex}" >/dev/null && \
	pdflatex -halt-on-error -interaction=nonstopmode -jobname=main_preprint "\def\PREPRINT{}\input{main.tex}" | grep -E "Output written|Error"

arxiv: main_preprint.pdf
	rm -rf .arxiv_stage arxiv_preprint.tar.gz && mkdir -p .arxiv_stage/figures
	printf '\\def\\PREPRINT{}\n' | cat - main.tex > .arxiv_stage/main.tex
	cp llncs.cls splncs04.bst .arxiv_stage/
	cp main_preprint.bbl .arxiv_stage/main.bbl
	cp figures/callboard_mascot.pdf figures/shot_welcome.png figures/shot_profile.png figures/shot_board.png \
	   figures/shot_venue.png figures/fig_project_posterior.pdf figures/shot_project.png figures/shot_changes.png \
	   figures/fig_architecture.pdf .arxiv_stage/figures/
	cd .arxiv_stage && pdflatex -halt-on-error -interaction=nonstopmode main.tex >/dev/null && \
	   pdflatex -halt-on-error -interaction=nonstopmode main.tex >/dev/null && \
	   rm -f main.aux main.log main.out main.pdf && \
	   tar -czf ../arxiv_preprint.tar.gz main.tex main.bbl llncs.cls splncs04.bst figures/
	rm -rf .arxiv_stage
	@echo "Built arxiv_preprint.tar.gz cleanly with zero LaTeX errors."

.PHONY: all preprint arxiv
